"""Dispatch exact Session traffic only on the authenticated Runtime listener."""

import json
import re
from collections import defaultdict, deque
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.errors.runtime_session import RuntimeSessionConflictError
from src.backend.domain.owner_audit import AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget
from src.backend.domain.runtime_operation import RuntimeOperationOutcome, RuntimeProofPurpose
from src.backend.infrastructure.adapters.runtime_signatures import (
    PROOF_BODY_LIMIT, RuntimeSignatureVerifier, RuntimeWireRequest, load_runtime_public_key,
)
from src.backend.infrastructure.database.sqlalchemy.session import Database, RepositoryScope
from src.backend.services.contracts.owner_control import OwnerControlReader
from src.backend.services.models.runtime_enrollment import (
    CertificateProbe, EnrollmentProofInput, EnrollmentSubmission, SignedEnrollmentInput,
)
from src.backend.services.models.runtime_sessions import SessionChallengeInput, SignedSessionInput
from src.backend.services.runtime_sessions import RuntimeSessions
from src.backend.services.runtime_enrollment import RuntimeEnrollment

_SESSION_ROUTES = {
    b"/runtime/v1/sessions": frozenset({
        RuntimeProofPurpose.SESSION_CREATE, RuntimeProofPurpose.SESSION_REPLACE,
        RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL,
    }),
    b"/runtime/v1/sessions/inspect": frozenset({RuntimeProofPurpose.SESSION_INSPECT}),
    b"/runtime/v1/operations/recover": frozenset({RuntimeProofPurpose.OPERATION_RECOVERY}),
}
_CHALLENGE = b"/runtime/v1/challenges"
_ENROLL = b"/runtime/v1/enrollments"
_COMPLETE = b"/runtime/v1/enrollments/complete"
_RECOVER = b"/runtime/v1/operations/recover"
_FINGERPRINT = re.compile(r"[a-f0-9]{64}")
_SINGLETON_FIELDS = {
    b"signature", b"signature-input", b"content-digest", b"content-type", b"lighthouse-runtime",
    b"authorization", b"lighthouse-machine-certificate",
}
_NO_CACHE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def _error(status: int, code: str) -> JSONResponse:
    """Return a finite sanitized error without echoing authorization input."""
    return JSONResponse({"code":code}, status_code=status, headers=_NO_CACHE)


def _unique_members(fields: list[tuple[str, object]]) -> dict[str, object]:
    """Reject duplicate keys at every nesting level before model validation."""
    result: dict[str, object] = {}
    for name, value in fields:
        if name in result:
            raise ValueError("Duplicate member")
        result[name] = value
    return result


def _machine(headers: tuple[tuple[bytes, bytes], ...]) -> str:
    """Read exactly one TLS-derived fingerprint over the pinned upstream listener."""
    fingerprints = [v for k,v in headers if k == b"lighthouse-machine-certificate"]
    if (len(fingerprints) != 1 or not _FINGERPRINT.fullmatch(fingerprints[0].decode("ascii"))):
        raise RuntimeProofError("Runtime proof rejected")
    return fingerprints[0].decode("ascii")


def _framing(headers: tuple[tuple[bytes, bytes], ...]) -> None:
    """Reject ambiguous framing including caller-controlled encoding and trailers."""
    if sum(len(k)+len(v)+4 for k,v in headers) > 16384:
        raise ValueError("Runtime headers exceed limit")
    if any(key in (b"content-encoding", b"trailer", b"te", b"transfer-encoding") for key, _ in headers):
        raise ValueError("Unsupported Runtime framing")
    seen = set()
    for key, value in headers:
        if key in _SINGLETON_FIELDS:
            if key in seen or b"," in value:
                raise ValueError("Ambiguous Runtime header")
            seen.add(key)
    if [v for k,v in headers if k == b"content-type"] != [b"application/json"]:
        raise ValueError("Invalid Runtime content type")
    if [v for k,v in headers if k == b"host"] != [b"127.0.0.1"]:
        raise ValueError("Invalid Runtime upstream authority")


class _ProofRate:
    """Bound one admission budget by exact certificate and globally."""

    def __init__(self, *, per_certificate: int = 60, global_limit: int = 240) -> None:
        """Initialize a single process-local admission budget; nonce state is durable."""
        self._per_certificate, self._global_limit = per_certificate, global_limit
        self._events: deque[tuple[float,str]] = deque()
        self._counts: dict[str,int] = defaultdict(int)
        self._guard = Lock()

    def take(self, certificate: str) -> bool:
        """Apply the configured per-certificate and total rolling-minute limits."""
        with self._guard:
            now = monotonic()
            while self._events and self._events[0][0] <= now - 60:
                _, cert = self._events.popleft()
                self._counts[cert] -= 1
                if self._counts[cert] == 0:
                    del self._counts[cert]
            if len(self._events) >= self._global_limit or self._counts.get(certificate, 0) >= self._per_certificate:
                return False
            self._events.append((now,certificate))
            self._counts[certificate] += 1
            return True


class RuntimeSessionHttp:
    """Keep HTTP translation separate from proof validation and transaction policy.

    Never add this handler to the Owner app. Verified proxy TLS is established
    by the Runtime listener before ASGI; identity headers alone are insufficient.
    """

    def __init__(self, database: Database, control: OwnerControlReader, origin: str) -> None:
        """Bind one worker-local repository factory and fixed installation origin."""
        self._database, self._control = database, control
        self._verifier = RuntimeSignatureVerifier(origin)
        self._rate = _ProofRate()
        self._failure_audit = _ProofRate(per_certificate=2, global_limit=24)

    def _record_rejection(self, certificate: str) -> None:
        """Sample denied proof attempts without retaining any caller identity or bytes."""
        if not self._failure_audit.take(certificate):
            return
        try:
            with self._database.open() as scope, scope.transactions.transaction():
                scope.owner_audit.append(AuditEntry(
                    uuid4(), AuditEventKind.RUNTIME_PROOF_REJECTED, AuditActor.UNVERIFIED, None,
                    AuditTarget.INSTALLATION, None, None, uuid4(), AuditOutcome.DENIED, AuditReason.INVALID_PROOF,
                ))
        except PersistenceError:
            # Unattributed reporting is best effort, not permission to recursively audit.
            pass

    def _service(self, scope: RepositoryScope) -> RuntimeSessions:
        """Wire the Session service to one worker-local graph."""
        return RuntimeSessions(scope.runtime_sessions, scope.registry, scope.owner_security, self._control,
                               scope.owner_sessions, scope.owner_audit, scope.transactions)

    async def dispatch(self, request: Request) -> JSONResponse:
        """Admit exact POST paths, then validate bounded bytes in their original form."""
        target = request.scope.get("raw_path")
        if (request.method != "POST" or request.scope.get("query_string")
                or (target not in (_CHALLENGE,_ENROLL,_COMPLETE) and target not in _SESSION_ROUTES)):
            return _error(404,"runtime_route_not_found")
        certificate = None
        try:
            headers = tuple(request.scope["headers"])
            _framing(headers)
            certificate = _machine(headers)
            chunks = bytearray()
            async for chunk in request.stream():
                if len(chunks)+len(chunk)>PROOF_BODY_LIMIT:
                    return _error(413,"runtime_body_too_large")
                chunks.extend(chunk)
            body = bytes(chunks)
            parsed = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_members,
                                parse_constant=self._reject_json_constant)
            if not isinstance(parsed,dict):
                return _error(422,"invalid_runtime_request")
            if target == _CHALLENGE and parsed.get("purpose") == "certificate_probe":
                if not self._rate.take(certificate):
                    return _error(429,"runtime_rate_limited")
                return await run_in_threadpool(self._observe,CertificateProbe.model_validate(parsed),certificate)
            if target == _CHALLENGE and "fingerprint" in parsed:
                return await run_in_threadpool(self._enrollment_challenge,EnrollmentProofInput.model_validate(parsed),certificate)
            if target == _CHALLENGE:
                data = SessionChallengeInput.model_validate(parsed)
                return await run_in_threadpool(self._challenge, data, certificate)
            if target == _ENROLL:
                if not self._rate.take(certificate):
                    return _error(429,"runtime_rate_limited")
                return await run_in_threadpool(self._upload,EnrollmentSubmission.model_validate(parsed),certificate)
            if target == _COMPLETE or (target == _RECOVER and "fingerprint" in parsed):
                data = SignedEnrollmentInput.model_validate(parsed)
                if (target == _COMPLETE) != (data.purpose in (
                    RuntimeProofPurpose.ENROLLMENT_COMPLETE, RuntimeProofPurpose.TRANSITION_PROOF,
                )):
                    return _error(404,"runtime_route_not_found")
                if not self._rate.take(certificate):
                    return _error(429,"runtime_rate_limited")
                return await run_in_threadpool(self._signed_enrollment,data,RuntimeWireRequest(target,body,headers),certificate)
            data = SignedSessionInput.model_validate(parsed)
            if data.purpose not in _SESSION_ROUTES[target]:
                return _error(404,"runtime_route_not_found")
            if not self._rate.take(certificate):
                return _error(429,"runtime_rate_limited")
            wire = RuntimeWireRequest(target,body,headers)
            return await run_in_threadpool(self._signed, data, wire, certificate)
        except RuntimeProofError:
            if certificate is not None:
                await run_in_threadpool(self._record_rejection, certificate)
            return _error(401,"runtime_proof_rejected")
        except RuntimeSessionConflictError:
            return _error(409,"runtime_operation_held")
        except OwnerRecoveryRequiredError:
            return _error(503,"runtime_recovery_required")
        except PersistenceError:
            return _error(503,"runtime_storage_unconfirmed")
        except (ValueError, UnicodeError, ValidationError, RecursionError):
            return _error(422,"invalid_runtime_request")

    @staticmethod
    def _reject_json_constant(_: str) -> None:
        """Reject JSON extensions such as NaN and Infinity."""
        raise ValueError("Invalid JSON constant")

    def _challenge(self, command: SessionChallengeInput, certificate: str) -> JSONResponse:
        """Return exact public proposal values, with no cache or authority claim."""
        with self._database.open() as scope:
            output = self._service(scope).issue_challenge(command,certificate)
        return JSONResponse(output.model_dump(mode="json"),headers=_NO_CACHE)

    def _signed(self, command: SignedSessionInput, wire: RuntimeWireRequest, certificate: str) -> JSONResponse:
        """Resolve public material, verify outside transactions and finalize under locks."""
        with self._database.open() as scope:
            service = self._service(scope)
            spki = service.public_key(command,certificate)
            proof = self._verifier.verify(wire,key_id=str(command.authentication_key_uid),
                                          public_spki=spki,needs_execution_secret=True)
            result = service.settle(command,proof,verified_public_spki=spki)
        if result.historical:
            return _error(410,"runtime_result_retention_elapsed")
        payload = result.model_dump(mode="json", exclude={"proposal_operation_uid", "proposal"}
                                    if result.proposal is None else None)
        if command.purpose is RuntimeProofPurpose.OPERATION_RECOVERY:
            status = 202 if result.outcome is None else 200
        elif command.purpose is RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL:
            status = 202
        elif result.outcome is RuntimeOperationOutcome.STALE:
            status = 409
        else:
            status = 200
        return JSONResponse(payload,status_code=status,headers=_NO_CACHE)


    def _enrollment(self, scope: RepositoryScope) -> RuntimeEnrollment:
        """Bind initial enrollment to the same Runtime transaction and audit graph."""
        return RuntimeEnrollment(scope.runtime_enrollment,scope.runtime_sessions,scope.registry,
                                 scope.owner_security,self._control,scope.owner_audit,scope.transactions)

    def _observe(self, request: CertificateProbe, certificate: str) -> JSONResponse:
        """Observe exact pending leaf through the authenticated ingress."""
        with self._database.open() as scope:
            result = self._enrollment(scope).observe(request,certificate)
        return JSONResponse(result.model_dump(mode="json"),headers=_NO_CACHE)

    def _upload(self, command: EnrollmentSubmission, certificate: str) -> JSONResponse:
        """Validate the candidate public key before opening a database scope."""
        spki = command.spki_bytes()
        load_runtime_public_key(spki)
        with self._database.open() as scope:
            result = self._enrollment(scope).upload(command,spki,certificate)
        return JSONResponse(result.model_dump(mode="json"),headers=_NO_CACHE)

    def _enrollment_challenge(self, command: EnrollmentProofInput, certificate: str) -> JSONResponse:
        """Give only a fresh proof challenge for the original candidate binding."""
        with self._database.open() as scope:
            result = self._enrollment(scope).challenge(command,certificate)
        return JSONResponse(result.model_dump(mode="json"),headers=_NO_CACHE)

    def _signed_enrollment(self, command: SignedEnrollmentInput, wire: RuntimeWireRequest,
                           certificate: str) -> JSONResponse:
        """Verify exact public candidate possession before settlement or recovery."""
        with self._database.open() as scope:
            service = self._enrollment(scope)
            spki = service.public_key(command,certificate)
            proof = self._verifier.verify(wire,key_id=command.fingerprint,public_spki=spki,
                                          needs_execution_secret=False)
            result = service.settle(command,proof,verified_spki=spki)
        if result is None:
            return _error(410,"runtime_result_retention_elapsed")
        status = 202 if command.purpose is RuntimeProofPurpose.OPERATION_RECOVERY and result.outcome is None else 200
        return JSONResponse(result.model_dump(mode="json"),status_code=status,headers=_NO_CACHE)

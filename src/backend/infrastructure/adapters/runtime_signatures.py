"""Verify the Pass 3 RFC 9421 profile at the authenticated Runtime listener.

This adapter is pure local verification. Callers supply candidate public key
material previously resolved from state; no URL, database or key discovery
occurs here. Current eligibility, final time and one-use state belong to the
Runtime application transaction, not to successful signature verification.
"""

import base64
from collections.abc import Iterable
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
import re
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import UUID

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ec import EllipticCurvePublicKey, SECP256R1
from http_message_signatures import HTTPMessageVerifier, MappingKeyResolver, algorithms
from http_message_signatures.exceptions import HTTPMessageSignaturesException

from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.runtime_proof import VerifiedRuntimeProof

RUNTIME_PATHS = frozenset({
    "/runtime/v1/challenges",
    "/runtime/v1/enrollments",
    "/runtime/v1/enrollments/complete",
    "/runtime/v1/sessions",
    "/runtime/v1/operations/recover",
    "/runtime/v1/sessions/inspect",
    "/runtime/v1/heartbeats",
    "/runtime/v1/heartbeats/recover",
})
SESSION_PATHS = frozenset({"/runtime/v1/sessions", "/runtime/v1/sessions/inspect",
                           "/runtime/v1/heartbeats", "/runtime/v1/heartbeats/recover"})
SIGNED_PATHS = SESSION_PATHS | {"/runtime/v1/enrollments/complete", "/runtime/v1/operations/recover"}
PROOF_BODY_LIMIT = 16 * 1024
TAG = "lighthouse-runtime-v1"
ALGORITHM = algorithms.ECDSA_P256_SHA256
_FIELDS = ("@method", "@authority", "@target-uri", "content-type", "content-digest",
           "lighthouse-runtime", "lighthouse-machine-certificate")
_HEADERS = frozenset(_FIELDS[3:]) | {"authorization", "signature", "signature-input"}
_PARAMETERS = frozenset({"alg", "created", "expires", "keyid", "nonce", "tag"})
_FINGERPRINT = re.compile(r"[a-f0-9]{64}\Z")
_SECRET = re.compile(r"[A-Za-z0-9_-]{43}\Z")
_DIGEST = re.compile(r"sha-256=:([A-Za-z0-9+/]{43}=):\Z")


@dataclass(frozen=True, slots=True)
class RuntimeWireRequest:
    """Retain the exact admitted target and body, without exposing proof in repr."""

    raw_target: bytes
    body: bytes = field(repr=False)
    headers: tuple[tuple[bytes, bytes], ...] = field(repr=False)


def _reject() -> RuntimeProofError:
    """Build a uniform failure with no input details."""
    return RuntimeProofError("Runtime proof rejected")


def fixed_https_origin(value: str) -> str:
    """Validate an operator-configured HTTPS origin; allow no URL path or aliases.

    The exact string becomes the signed external origin. No incoming Host,
    forwarded header or untrusted URI can override it.
    """
    try:
        parsed = urlsplit(value)
        if (not value.isascii() or any(ord(c) < 33 for c in value)
                or parsed.scheme != "https" or parsed.username is not None
                or parsed.password is not None or parsed.path or parsed.query
                or parsed.fragment or not parsed.hostname
                or not parsed.netloc.startswith(parsed.hostname)
                or parsed.netloc != (parsed.hostname if parsed.port is None
                                     else f"{parsed.hostname}:{parsed.port}")
                or parsed.port == 0 or value != f"https://{parsed.netloc}"
                or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", parsed.hostname)):
            raise ValueError
    except ValueError:
        raise RuntimeProofError("Invalid configured Runtime origin") from None
    return value


def _uid(text: str) -> UUID:
    """Return the exact native nonzero UUID, without accepting textual aliases."""
    try:
        uid = UUID(text)
    except ValueError:
        raise _reject() from None
    if uid.int == 0 or str(uid) != text:
        raise _reject()
    return uid


def _token32(value: str) -> bytes:
    """Decode one canonical unpadded base64url encoding of 32 bytes."""
    if not _SECRET.fullmatch(value):
        raise _reject()
    result = base64.urlsafe_b64decode(value + "=")
    if len(result) != 32 or base64.urlsafe_b64encode(result).decode().rstrip("=") != value:
        raise _reject()
    return result


def _header_fields(raw: Iterable[tuple[bytes, bytes]]) -> dict[str, str]:
    """Reject repeated or proxy-joined protected fields before interpretation.

    None of the supported singleton fields may contain a comma in this
    profile. The pinned Caddy replacer joins repeated values with a comma.
    """
    fields: dict[str, str] = {}
    try:
        for raw_key, raw_value in raw:
            key = raw_key.decode("ascii").lower()
            if key in {"content-encoding", "trailer", "te"}:
                raise _reject()
            if key not in _HEADERS:
                continue
            value = raw_value.decode("ascii")
            if key in fields or "," in value or not value or value.strip() != value or not value.isprintable():
                raise _reject()
            fields[key] = value
    except UnicodeError:
        raise _reject() from None
    return fields


def load_runtime_public_key(spki: bytes) -> EllipticCurvePublicKey:
    """Accept canonical DER SPKI on P-256 only, never private or remote keys."""
    try:
        value = serialization.load_der_public_key(spki)
        if (not isinstance(value, EllipticCurvePublicKey) or not isinstance(value.curve, SECP256R1)
                or value.public_bytes(serialization.Encoding.DER,
                                      serialization.PublicFormat.SubjectPublicKeyInfo) != spki):
            raise ValueError
    except (TypeError, ValueError, UnsupportedAlgorithm):
        raise _reject() from None
    return value


class RuntimeSignatureVerifier:
    """Verify one exact wire request with bound key material on a fixed origin."""

    def __init__(self, origin: str) -> None:
        """Validate the operator setting once without opening network connections."""
        self._origin = fixed_https_origin(origin)

    def verify(
        self, request: RuntimeWireRequest, *, key_id: str, public_spki: bytes,
        needs_execution_secret: bool,
    ) -> VerifiedRuntimeProof:
        """Verify exact tag, coverage, SHA-256 body digest and resolved public key.

        Args:
            request: Exact POST target, bytes and raw headers after proxy admission.
            key_id: Previously resolved canonical key UID or candidate fingerprint.
            public_spki: Public DER from the resolved state, never from a wire key URL.
            needs_execution_secret: True for Sessions and Session recovery. The
                operation kind, not caller input, must decide the recovery policy.

        Raises:
            RuntimeProofError: Invalid, unexpected, ambiguous or unverified proof.
        """
        try:
            target = request.raw_target.decode("ascii")
        except UnicodeError:
            raise _reject() from None
        if (target not in SIGNED_PATHS or not 1 <= len(request.body) <= PROOF_BODY_LIMIT
                or target in SESSION_PATHS and not needs_execution_secret):
            raise _reject()
        fields = _header_fields(request.headers)
        components = _FIELDS + (("authorization",) if needs_execution_secret else ())
        expected = _HEADERS - (set() if needs_execution_secret else {"authorization"})
        if fields.keys() != expected or fields["content-type"] != "application/json":
            raise _reject()
        runtime_uid = _uid(fields["lighthouse-runtime"])
        fingerprint = fields["lighthouse-machine-certificate"]
        match = _DIGEST.fullmatch(fields["content-digest"])
        if not _FINGERPRINT.fullmatch(fingerprint) or match is None:
            raise _reject()
        # Require canonical standard base64 as well as the library's digest verification.
        if not compare_digest(base64.b64encode(sha256(request.body).digest()).decode(), match[1]):
            raise _reject()
        execution = None
        if needs_execution_secret:
            scheme, _, value = fields["authorization"].partition(" ")
            if scheme != "Bearer":
                raise _reject()
            execution = sha256(_token32(value)).digest()
        public = load_runtime_public_key(public_spki)
        if _FINGERPRINT.fullmatch(key_id):
            if target in SESSION_PATHS or not compare_digest(sha256(public_spki).hexdigest(), key_id):
                raise _reject()
        else:
            _uid(key_id)
        verification = HTTPMessageVerifier(
            signature_algorithm=ALGORITHM,
            key_resolver=MappingKeyResolver(public_keys={key_id: public}, private_keys={}),
        )
        message = SimpleNamespace(method="POST", url=self._origin + target, headers=fields)
        try:
            proofs = verification.verify(
                message, expect_label="runtime", expect_tag=TAG,
                require_components=components, body=request.body,
            )
        except (HTTPMessageSignaturesException, ValueError, KeyError):
            raise _reject() from None
        if len(proofs) != 1:
            raise _reject()
        proof = proofs[0]
        params = proof.parameters
        coverage = {f'"{key}"' for key in components} | {'"@signature-params"'}
        if (proof.label != "runtime" or proof.algorithm is not ALGORITHM
                or set(proof.covered_components) != coverage or params.keys() != _PARAMETERS
                or params["keyid"] != key_id or params["alg"] != ALGORITHM.algorithm_id
                or params["tag"] != TAG or proof.body != request.body):
            raise _reject()
        created, expires, nonce = params["created"], params["expires"], params["nonce"]
        if (type(created) is not int or type(expires) is not int or not isinstance(nonce, str)
                or created <= 0 or not 0 < expires - created <= 60):
            raise _reject()
        _token32(nonce)
        return VerifiedRuntimeProof(runtime_uid, key_id, fingerprint, nonce, created, expires, execution)

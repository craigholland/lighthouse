"""Prepare immutable Runtime requests with the existing RFC 9421 signing library."""

from datetime import UTC, datetime
import re
from types import SimpleNamespace

from http_message_signatures import HTTPMessageSigner
from http_message_signatures.exceptions import HTTPMessageSignaturesException

from src.backend.domain.errors.runtime_client import RuntimeClientProtocolError
from src.backend.infrastructure.adapters.runtime_signatures import ALGORITHM, PROOF_BODY_LIMIT, SIGNED_PATHS, TAG, fixed_https_origin
from src.backend.services.contracts.runtime_client import PreparedRuntimeRequest, RuntimeSigner
from src.backend.services.models.runtime_sessions import canonical_v4, decode_256, encode_256

_COVERED = (
    "@method", "@authority", "@target-uri", "content-type", "content-digest",
    "lighthouse-runtime", "lighthouse-machine-certificate",
)
_HEX = re.compile(r"[a-f0-9]{64}\Z")


class RuntimeRequestPreparation:
    """Select one fixed origin and pass only immutable signature bytes to custody."""

    def __init__(self, origin: str, signer: RuntimeSigner) -> None:
        """Validate the predetermined external origin without opening a connection."""
        self._origin = fixed_https_origin(origin)
        self._signer = signer

    async def prepare(
        self, *, path: str, body: bytes, runtime_uid: str, machine_fingerprint: str,
        key_id: str, nonce: str, issued_at: int, expires_at: int, deadline: float,
        execution_secret: bytes | None = None,
    ) -> PreparedRuntimeRequest:
        """Sign one exact existing Runtime target/body and return its wire representation.

        Args:
            path: One exact signed path already admitted by the backend profile.
            body: The immutable original JSON byte string.
            runtime_uid: Canonical UUIDv4 of the selected Runtime.
            machine_fingerprint: SHA-256 of the selected Machine public leaf DER.
            key_id: The registration UUID or, for a candidate, public SPKI digest.
            nonce: The approved challenge's canonical unpadded encoding.
            issued_at: Original challenge Unix seconds.
            expires_at: Original challenge expiry Unix seconds.
            deadline: Local monotonic custody deadline.
            execution_secret: Original 32-byte execution secret, if required for the route.

        Raises:
            RuntimeClientProtocolError: The exact signing input or output was invalid.
        """
        try:
            if (path not in SIGNED_PATHS or type(body) is not bytes or not 1 <= len(body) <= PROOF_BODY_LIMIT
                    or not _HEX.fullmatch(machine_fingerprint)
                    or type(issued_at) is not int or type(expires_at) is not int
                    or not 0 <= issued_at < expires_at
                    or execution_secret is not None and (type(execution_secret) is not bytes
                                                         or len(execution_secret) != 32)):
                raise ValueError
            canonical_v4(runtime_uid)
            candidate_proof = path == "/runtime/v1/enrollments/complete" or (
                path == "/runtime/v1/operations/recover" and execution_secret is None
            )
            if candidate_proof:
                if not _HEX.fullmatch(key_id) or execution_secret is not None:
                    raise ValueError
            else:
                canonical_v4(key_id)
                if execution_secret is None:
                    raise ValueError
            decode_256(nonce)
            headers = {
                "Content-Type": "application/json",
                "Lighthouse-Runtime": runtime_uid,
                "Lighthouse-Machine-Certificate": machine_fingerprint,
            }
            fields = _COVERED
            if execution_secret is not None:
                headers["Authorization"] = "Bearer " + encode_256(execution_secret)
                fields += ("authorization",)
            message = SimpleNamespace(method="POST", url=self._origin + path, headers=headers)
            codec = HTTPMessageSigner(signature_algorithm=ALGORITHM)
            prepared = codec.prepare(
                message, key_id=key_id, body=body, label="runtime", tag=TAG, nonce=nonce,
                created=datetime.fromtimestamp(issued_at, UTC), expires=datetime.fromtimestamp(expires_at, UTC),
                covered_component_ids=fields,
            )
        except (ValueError, TypeError, OSError, OverflowError, HTTPMessageSignaturesException):
            raise RuntimeClientProtocolError("Invalid Runtime signing request") from None
        signature = await self._signer.sign(prepared.signature_base, deadline=deadline)
        if type(signature) is not bytes or len(signature) != 64:
            raise RuntimeClientProtocolError("Invalid Runtime signature representation")
        try:
            codec.apply(message, prepared, signature)
        except HTTPMessageSignaturesException:
            raise RuntimeClientProtocolError("Runtime signature could not be applied") from None
        return PreparedRuntimeRequest("POST", message.url, body, tuple(message.headers.items()))

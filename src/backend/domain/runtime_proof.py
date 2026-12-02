"""Carry the native result of cryptographic verification, not Runtime authority."""

from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True, slots=True)
class VerifiedRuntimeProof:
    """Bind one verified request to its public key and challenge.

    Created and expiry are integer UTC epoch seconds supplied by the server
    challenge. The final application transaction must still check fresh time,
    state and nonce use. Execution material is represented only by its SHA-256
    verifier when the route requires a per-execution secret.
    """

    runtime_uid: UUID
    key_id: str
    machine_fingerprint: str
    nonce: str = field(repr=False)
    created: int
    expires: int
    execution_verifier: bytes | None = field(repr=False)

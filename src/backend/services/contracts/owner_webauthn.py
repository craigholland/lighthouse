"""Application port for verifying the selected Owner WebAuthn profile."""

from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class VerifiedOwnerCredential:
    """Verified public COSE key material and initial authenticator counter."""

    credential_id: bytes = field(repr=False)
    public_key: bytes = field(repr=False)
    sign_count: int


class OwnerWebAuthnVerifier(Protocol):
    """Generate options and verify bounded responses without database access."""

    def registration_options(self, owner_uid: UUID, challenge: bytes) -> str:
        """Serialize the fixed native Owner registration options."""
        ...

    def assertion_options(self, credential_ids: tuple[bytes, ...], challenge: bytes) -> str:
        """Serialize verification options for known credential identifiers."""
        ...

    def verify_registration(self, response: bytes, challenge: bytes) -> VerifiedOwnerCredential:
        """Validate registration or raise a sanitized OwnerAuthorizationError."""
        ...

    def verify_assertion(
        self, response: bytes, challenge: bytes, credential: VerifiedOwnerCredential,
        owner_uid: UUID,
    ) -> int:
        """Validate signed local user verification and return the new counter."""
        ...

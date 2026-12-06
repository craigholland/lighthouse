"""Define cryptography and Node evidence capabilities used by credential issuance."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.runtime_credential import GeneratedRuntimeKey, RuntimePossession


class RuntimeKeyGenerator(Protocol):
    """Generate Ed25519 with an established library, outside database transactions.

    RuntimeCredentialService consumes this port; MVP-02B supplies the cryptography
    adapter. Return public SubjectPublicKeyInfo DER and private unencrypted PKCS8
    PEM for protected manual provisioning. Raise RuntimeKeyGenerationError with
    no key material on failure. No file, vault, log or network custody is implied.
    """

    def generate(self) -> GeneratedRuntimeKey:
        """Return one fresh independently generated key pair, or a sanitized error."""
        ...


class RuntimeProofReader(Protocol):
    """Query the Node's proof evidence without duplicating its authority.

    RuntimeCredentialService consumes this outside a database transaction. The
    MVP-03 Backend-to-Node adapter returns None for no proof of this exact pair,
    or raises NodeUnavailableError on an unavailable/unverifiable response. It
    returns no private key or Session. Until that adapter exists, summaries say
    UNKNOWN rather than treating a saved file as authenticated participation.
    """

    def get_possession(self, runtime_uid: UUID, credential_uid: UUID) -> RuntimePossession | None:
        """Return evidence for the requested current Runtime/credential pair only."""
        ...

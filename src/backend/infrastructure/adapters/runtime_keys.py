"""Generate ephemeral Runtime keys with the established cryptography formats."""

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.registry import RuntimeKeyGenerationError
from src.backend.domain.runtime_credential import GeneratedRuntimeKey


class Ed25519RuntimeKeyGenerator:
    """Generate independent keys without network, store, file or log custody."""

    def generate(self) -> GeneratedRuntimeKey:
        """Return public SPKI DER and protected-save-only PKCS8 PEM."""
        try:
            key = Ed25519PrivateKey.generate()
            return GeneratedRuntimeKey(
                key.public_key().public_bytes(
                    serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
                ),
                key.private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
                ),
            )
        except (UnsupportedAlgorithm, ValueError, OSError):
            raise RuntimeKeyGenerationError(error_messages.RUNTIME_KEY_GENERATION_UNAVAILABLE) from None

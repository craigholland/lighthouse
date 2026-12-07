"""Verify the approved Runtime proof with established Ed25519 primitives."""

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_der_public_key

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.registry import NodeUnavailableError


class Ed25519RuntimeSignatureVerifier:
    """Verify stored public keys; never load or request Runtime private material."""

    def verify(self, public_key: bytes, payload: bytes, signature: bytes) -> bool:
        """Return false for invalid signatures; fail closed for bad key authority."""
        try:
            key = load_der_public_key(public_key)
            if not isinstance(key, Ed25519PublicKey):
                raise ValueError(error_messages.UNEXPECTED_PUBLIC_KEY_TYPE)
            key.verify(signature, payload)
        except InvalidSignature:
            return False
        except (ValueError, TypeError, UnsupportedAlgorithm):
            raise NodeUnavailableError(error_messages.RUNTIME_SIGNATURE_VERIFICATION_IS_UNAVAILABLE) from None
        return True

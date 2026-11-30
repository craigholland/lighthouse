"""Define protected token retention required by the authorization application."""

from typing import Protocol

from src.backend.domain.github.authorization import GithubTokens


class CredentialStore(Protocol):
    """Application-owned protected storage for access/refresh pairs.

    Consumers use opaque keys rather than native platform targets. Implementations
    must not fall back to plaintext storage. CredentialError identifies unavailable
    or failed protection; an exception does not prove a write had no effect.
    Callers confirm retention through readback and own compensation/reconnection.
    This capability neither enumerates unrelated credentials nor revokes grants.
    """

    @property
    def available(self) -> bool:
        """Whether the adapter can offer its protected-store capability.

        Availability is a readiness hint, not proof that a particular write will work.
        """
        ...
    def put(self, key: str, tokens: GithubTokens) -> None:
        """Retain or replace the pair at a caller-selected opaque reference.

        Args:
            key: Application-generated protected-store reference.
            tokens: Backend-only pair and expiry timestamps.

        Raises:
            CredentialError: Protection or retention could not be confirmed.

        The caller must verify readback before reporting registration/rotation success.
        """
        ...
    def get(self, key: str) -> GithubTokens | None:
        """Read a retained pair, returning None only for a genuinely absent entry.

        Raises:
            CredentialError: The target, stored value or protected read is invalid.

        Missing credentials require a fresh authorization rather than a plaintext copy.
        """
        ...
    def delete(self, key: str) -> None:
        """Remove the selected protected entry; an already absent entry is harmless.

        Raises:
            CredentialError: Target validation, availability or native cleanup fails.

        This is local cleanup, not provider token revocation or broad vault deletion.
        """
        ...

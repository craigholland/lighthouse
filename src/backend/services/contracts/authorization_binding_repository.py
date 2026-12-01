"""Define registration-owned binding persistence and guarded refresh transitions."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.github.authorization import AuthorizationBinding


class AuthorizationBindingRepository(Protocol):
    """Storage for one non-secret authorization association per local account.

    Registration consumes this contract alongside protected token storage. SQL
    operations join the explicitly injected application transaction; repositories
    never commit that shared scope. There is no joint database/vault transaction.
    Commit may succeed before acknowledgement fails, so consumers reconcile actual
    state in a fresh scope. Refresh claims compare account, credential reference
    and state; they are not a lock over every registration/check operation.
    The outer caller owns connection lifetime and deliberate schema provisioning.
    """

    def get(self, repo_account_uid: UUID) -> AuthorizationBinding | None:
        """Return the stored association for a local account, or None when unbound.

        Invalid or unavailable storage raises rather than establishing absence or
        provider health. No token material is returned by this operation.
        """
        ...
    def save(self, binding: AuthorizationBinding) -> None:
        """Insert or replace the account's association in ready refresh state.

        Args:
            binding: Non-secret evidence and reference to an already protected pair.

        A missing account raises LookupError. A new binding has its own application-generated uid;
        an existing binding requires that same uid, even on reconnect. A competing
        new identity raises ValueError rather than replacing the stored identity.
        This replaces binding metadata, not account fields or binding uid;
        acknowledgement failure may need readback before a credential is discarded.
        """
        ...
    def claim_refresh(self, repo_account_uid: UUID, credential_key: str) -> bool:
        """Atomically claim a ready association with the expected credential reference.

        Returns:
            True after ready becomes refreshing; False for a missing, replaced or
            non-ready binding. Operational failures propagate.

        Callers re-read the protected pair after claiming, since another process may
        have rotated the same reference before this claim was obtained.
        """
        ...
    def finish_refresh(self, repo_account_uid: UUID, credential_key: str, *, succeeded: bool) -> bool:
        """Complete only the same credential reference still in refreshing state.

        Args:
            repo_account_uid: Local account whose claim is being completed.
            credential_key: Expected reference, preventing overwrite of reconnection.
            succeeded: Set ready on confirmed retention, otherwise attention.

        Returns:
            Whether that exact in-progress claim was updated. False does not mean a
            newer binding should be replaced or an old refresh retried.
        """
        ...

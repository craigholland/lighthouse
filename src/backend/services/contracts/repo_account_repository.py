"""Define RepoAccountService-owned create/read storage capabilities."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.repo_account import RepoAccount


class RepoAccountRepository(Protocol):
    """Native metadata storage required by RepoAccountService.

    Implementations return domain RepoAccount values and distinguish missing data
    from failed reads. Storage enforces local/external identity constraints and
    participates in the explicitly shared application transaction without committing;
    test-owned storage can be in memory. The contract
    adds no provider lookup, editing, authorization or resource-management API.
    The outer caller owns adapter construction and cleanup.
    """

    def add(self, account: RepoAccount) -> None:
        """Store metadata for a newly generated local account identity.

        Args:
            account: Native repository-owner metadata, never an authorization token.

        Duplicate local or numeric GitHub identities raise ValueError without
        replacing metadata. Operational failures use PersistenceError in the selected
        implementation, distinct from a known identity collision.
        """
        ...

    def get(self, repo_account_uid: UUID) -> RepoAccount | None:
        """Return the native account for a local UUID, or None when absent.

        Failed storage must raise rather than be represented as a missing account.
        Reading a record establishes no current provider authorization.
        """
        ...

    def list(self) -> tuple[RepoAccount, ...]:
        """Return a tuple of stored account metadata without an ordering policy.

        An empty tuple means a successful empty read, not unavailable storage.
        No provider discovery, filtering or authorization inference occurs.
        """
        ...

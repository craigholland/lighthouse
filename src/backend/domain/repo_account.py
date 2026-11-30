"""Own repository-owner metadata independently of credentials and access checks."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RepoAccount:
    """An immutable local record of a GitHub repository-owning account.

    Attributes:
        uid: Local record identity, distinct from GitHub identity.
        github_id: Stable external account ID; login changes do not change it.
        login: Observed account login, not a durable identity key.
        account_type: Personal-user or organization metadata.
        label: Optional local display label, empty by default.

    This dataclass performs no validation or provider lookup. Stored metadata
    does not establish active authorization or identify the authorizing user.
    """

    uid: UUID
    github_id: int
    login: str
    account_type: Literal["user", "organization"]
    label: str = ""

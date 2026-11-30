"""Storage capabilities consumed by RepoAccountService, in domain types."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.repo_account import RepoAccount


class RepoAccountRepository(Protocol):
    def add(self, account: RepoAccount) -> None: ...

    def get(self, account_id: UUID) -> RepoAccount | None: ...

    def list(self) -> tuple[RepoAccount, ...]: ...

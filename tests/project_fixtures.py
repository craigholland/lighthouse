"""Small test-owned Project/owner fixtures; no live provider or credential access."""

from uuid import UUID

from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB


ACCOUNT_ID = UUID(int=2)


def provision_owner(adapter):
    """Provision one synthetic owner before creating dependent Project records."""
    repository = RepoAccountDB(adapter)
    account = RepoAccount(ACCOUNT_ID, 10, "owner", "user")
    if repository.get(account.uid) is None:
        repository.add(account)
    return account

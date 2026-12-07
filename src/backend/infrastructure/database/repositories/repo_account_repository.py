"""Persist native repository-owner metadata within application transactions."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.database.models.repo_account_record import RepoAccountRecord
from src.backend.infrastructure.database.repositories._operations import operation


class RepoAccountRepository:
    """Translate metadata only; provider authorization and commit belong elsewhere."""

    def __init__(self, session: Session):
        """Retain the composing worker's Session without opening resources."""
        self._session = session

    def add(self, account: RepoAccount) -> None:
        """Flush new metadata; duplicate local/provider identities raise ValueError.

        Unknown constraints and operational errors remain PersistenceError. No
        collision replaces existing owner metadata or commits the shared scope.
        """
        with operation(self._session):
            self._session.add(RepoAccountRecord(uid=account.uid, github_id=account.github_id,
                login=account.login, account_type=account.account_type, label=account.label))
            try:
                self._session.flush()
            except IntegrityError as error:
                constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
                if constraint in ("pk_repo_accounts", "uq_repo_accounts_github_id"):
                    raise ValueError(error_messages.REPO_ACCOUNT_IDENTITY_ALREADY_EXISTS) from None
                raise

    def get(self, repo_account_uid: UUID) -> RepoAccount | None:
        """Return native metadata or None without establishing provider access."""
        with operation(self._session):
            row = self._session.get(RepoAccountRecord, repo_account_uid)
            return None if row is None else _native(row)

    def list(self) -> tuple[RepoAccount, ...]:
        """Return all native owners; failures never masquerade as an empty result."""
        with operation(self._session):
            return tuple(_native(row) for row in self._session.scalars(select(RepoAccountRecord)))


def _native(row: RepoAccountRecord) -> RepoAccount:
    """Translate persistence scalars before the caller closes its Session."""
    return RepoAccount(row.uid, row.github_id, row.login, row.account_type, row.label)

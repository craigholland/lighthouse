"""Persist non-secret bindings and atomic PostgreSQL refresh comparisons."""

from dataclasses import asdict
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.github.authorization import AuthorizationBinding
from src.backend.infrastructure.database.models.authorization_binding_record import AuthorizationBindingRecord as Record
from src.backend.infrastructure.database.repositories._operations import operation


class AuthorizationBindingRepository:
    """Own binding SQL while application scopes own commit and external sequencing.

    Reads lock an existing binding until the short scope ends. Final Project checks
    can therefore serialize against refresh/reconnect without holding a database
    lock during provider or protected-store calls. No gap lock is claimed for absence.
    """

    def __init__(self, session: Session):
        """Retain the caller's explicitly shared Session without database access."""
        self._session = session

    def get(self, repo_account_uid: UUID) -> AuthorizationBinding | None:
        """Read fresh locked state and return a detached domain association."""
        with operation(self._session):
            row = self._session.scalar(select(Record).where(Record.repo_account_uid == repo_account_uid)
                .with_for_update().execution_options(populate_existing=True))
            return None if row is None else _native(row)

    def save(self, binding: AuthorizationBinding) -> None:
        """Insert/replace metadata while preserving the association's permanent uid.

        The account relationship is unique. A competing binding identity raises
        ValueError instead of replacing it. PostgreSQL constraints arbitrate other
        conflicts; a shared transaction is never committed by this method.
        A missing owning account raises LookupError; operational failures remain
        sanitized PersistenceError and must not be mistaken for absence.
        """
        with operation(self._session):
            values = asdict(binding)
            values["refresh_state"] = "ready"
            statement = insert(Record).values(**values)
            statement = statement.on_conflict_do_update(index_elements=[Record.repo_account_uid],
                set_={name: getattr(statement.excluded, name) for name in values if name not in ("uid", "repo_account_uid")},
                where=Record.uid == statement.excluded.uid).returning(Record.uid)
            try:
                identity = self._session.scalar(statement)
            except IntegrityError as error:
                constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
                if constraint == "fk_repo_account_authorizations_repo_account_uid_repo_accounts":
                    raise LookupError(error_messages.REPO_ACCOUNT_DOES_NOT_EXIST) from None
                raise
            if identity is None:
                raise ValueError(error_messages.AUTHORIZATION_BINDING_IDENTITY_CANNOT_CHANGE)

    def claim_refresh(self, repo_account_uid: UUID, credential_key: str) -> bool:
        """Compare and claim ready state; the application commits before external I/O."""
        return self._transition(repo_account_uid, credential_key, "ready", "refreshing")

    def finish_refresh(self, repo_account_uid: UUID, credential_key: str, *, succeeded: bool) -> bool:
        """Complete only the same in-progress reference, never a newer reconnect."""
        return self._transition(repo_account_uid, credential_key, "refreshing", "ready" if succeeded else "attention")

    def _transition(self, repo_account_uid: UUID, key: str, expected: str, replacement: str) -> bool:
        """Perform one guarded state change without reading protected credentials."""
        with operation(self._session):
            result = self._session.execute(update(Record).where(Record.repo_account_uid == repo_account_uid,
                Record.credential_key == key, Record.refresh_state == expected).values(refresh_state=replacement))
            return result.rowcount == 1


def _native(row: Record) -> AuthorizationBinding:
    """Reject malformed stored metadata before constructing trusted native evidence.

    This preserves the prior binding shape checks without reading the protected
    entry or inferring provider health. Invalid persistence is never absence.
    """
    try:
        key = str(UUID(row.credential_key))
        if (type(row.uid) is not UUID or type(row.repo_account_uid) is not UUID
                or any(type(value) is not int or value <= 0 for value in (row.github_user_id, row.github_app_id, row.installation_id))
                or not isinstance(row.client_id, str) or not row.client_id
                or key != row.credential_key or type(row.authorized_at) not in (int, float)
                or not row.authorized_at > 0 or row.refresh_state not in ("ready", "refreshing", "attention")):
            raise ValueError
        return AuthorizationBinding(row.uid, row.repo_account_uid, row.github_user_id,
            row.github_app_id, row.installation_id, row.client_id, key, row.authorized_at, row.refresh_state)
    except (ValueError, TypeError, AttributeError):
        raise PersistenceError() from None

"""Persist and read Owner sessions on the request's PostgreSQL Session."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import insert, select, text, update
from sqlalchemy.orm import Session

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.owner_session import OwnerSession
from src.backend.infrastructure.database.models.owner_session_record import OwnerSessionRecord
from src.backend.infrastructure.database.repositories._operations import operation


class OwnerSessionRepository:
    """Session storage mechanics; the auth service owns gates and transactions."""

    def __init__(self, session: Session) -> None:
        """Bind the adapter to the worker-local database Session."""
        self._session = session

    def now(self) -> datetime:
        """Measure wall time after acquiring the relevant locks."""
        with operation(self._session):
            return self._session.execute(text("SELECT pg_catalog.clock_timestamp()")).scalar_one().astimezone(UTC)

    def by_verifier(self, verifier: bytes, *, lock: bool = False) -> OwnerSession | None:
        """Read without materializing the digest into the domain object."""
        with operation(self._session):
            table = OwnerSessionRecord
            stmt = select(
                table.uid, table.owner_uid, table.authority_epoch, table.created_at,
                table.last_activity_at, table.revoked_at,
            ).where(table.verifier == verifier)
            if lock:
                stmt = stmt.with_for_update()
            record = self._session.execute(stmt).one_or_none()
            return None if record is None else OwnerSession(*record)

    def by_uid(self, uid: UUID, *, lock: bool = False) -> OwnerSession | None:
        """Revalidate the approving Owner Session under the existing lock order."""
        table = OwnerSessionRecord
        statement = select(table.uid, table.owner_uid, table.authority_epoch, table.created_at,
                           table.last_activity_at, table.revoked_at).where(table.uid == uid)
        with operation(self._session):
            row = self._session.execute(statement.with_for_update() if lock else statement).one_or_none()
        return None if row is None else OwnerSession(*row)

    def replace(self, session: OwnerSession, verifier: bytes) -> None:
        """Write under a caller-held exclusive guard after successful fresh proof."""
        with operation(self._session):
            if session.revoked_at is not None or session.created_at != session.last_activity_at:
                raise ValueError("Only a newly issued Owner Session can replace its predecessor.")
            table = OwnerSessionRecord
            self._session.execute(
                update(table).where(
                    table.owner_uid == session.owner_uid, table.revoked_at.is_(None),
                ).values(revoked_at=session.created_at)
            )
            self._session.execute(insert(table).values(
                uid=session.uid, owner_uid=session.owner_uid, authority_epoch=session.authority_epoch,
                verifier=verifier, created_at=session.created_at,
                last_activity_at=session.last_activity_at,
            ))

    def touch(self, uid: UUID, now: datetime) -> None:
        """Update only idle activity for the caller's locked current Session."""
        with operation(self._session):
            table = OwnerSessionRecord
            changed = self._session.execute(
                update(table).where(
                    table.uid == uid, table.revoked_at.is_(None), table.last_activity_at <= now,
                ).values(last_activity_at=now).returning(table.uid)
            ).scalar_one_or_none()
            if changed is None:
                raise PersistenceError()

    def revoke(self, uid: UUID, now: datetime) -> None:
        """Revoke once without replacing the previous revocation instant."""
        with operation(self._session):
            table = OwnerSessionRecord
            self._session.execute(
                update(table).where(table.uid == uid, table.revoked_at.is_(None)).values(revoked_at=now)
            )

    def revoke_owner(self, owner_uid: UUID, now: datetime) -> None:
        """Revoke every Owner session without deleting any persisted history."""
        table = OwnerSessionRecord
        with operation(self._session):
            self._session.execute(update(table).where(
                table.owner_uid == owner_uid, table.revoked_at.is_(None),
            ).values(revoked_at=now))

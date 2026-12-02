"""SQL persistence for operation-bound Owner grants."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from src.backend.domain.errors.owner_security import OwnerAuthorizationError
from src.backend.domain.owner_grant import OwnerGrant, OwnerOperation
from src.backend.infrastructure.database.models.owner_grant_record import OwnerGrantRecord
from src.backend.infrastructure.database.repositories._operations import operation


class OwnerGrantRepository:
    """Use explicit caller transactions and atomic one-way SQL updates."""

    def __init__(self, session: Session) -> None:
        """Bind the worker-local SQLAlchemy Session."""
        self._session = session

    def get_by_operation(self, operation_uid: UUID) -> OwnerGrant | None:
        """Return the native snapshot for exactly one operation identifier."""
        t = OwnerGrantRecord
        with operation(self._session):
            row = self._session.execute(select(
                t.uid, t.operation_uid, t.session_uid, t.epoch, t.method, t.path, t.body_digest,
                t.challenge, t.issued_at, t.expires_at, t.attempted_at, t.verified_at, t.claimed_at,
                t.outcome,
            ).where(t.operation_uid == operation_uid)).one_or_none()
            if row is None:
                return None
            return OwnerGrant(
                row.uid, OwnerOperation(row.operation_uid, row.method, row.path, row.body_digest),
                row.session_uid, row.epoch, row.challenge, row.issued_at, row.expires_at,
                row.attempted_at, row.verified_at, row.claimed_at, row.outcome,
            )

    def count_issued(self, session_uid: UUID, since: datetime) -> int:
        """Count all recent requests for this Session, including consumed ones."""
        t = OwnerGrantRecord
        with operation(self._session):
            return self._session.execute(select(func.count()).select_from(t).where(
                t.session_uid == session_uid, t.issued_at > since,
            )).scalar_one()

    def issue(self, grant: OwnerGrant) -> None:
        """Persist a fresh challenge, not a preverified or preclaimed grant."""
        with operation(self._session):
            self._session.execute(insert(OwnerGrantRecord).values(
                uid=grant.uid, operation_uid=grant.operation.uid, session_uid=grant.session_uid,
                epoch=grant.epoch, method=grant.operation.method, path=grant.operation.path,
                body_digest=grant.operation.body_digest, challenge=grant.challenge,
                issued_at=grant.issued_at, expires_at=grant.expires_at,
            ))

    def reserve(self, uid: UUID, now: datetime) -> None:
        """Reserve exactly one attempt before checking the signature."""
        t = OwnerGrantRecord
        self._change(uid, (t.attempted_at.is_(None), t.issued_at <= now, t.expires_at > now),
                     attempted_at=now)

    def verify(self, uid: UUID, now: datetime) -> None:
        """Mark an outstanding proof verified once before expiration."""
        t = OwnerGrantRecord
        self._change(uid, (t.attempted_at.is_not(None), t.verified_at.is_(None), t.expires_at > now),
                     verified_at=now)

    def claim(self, uid: UUID, now: datetime) -> None:
        """Prevent a verified operation from being admitted twice."""
        t = OwnerGrantRecord
        self._change(uid, (t.verified_at.is_not(None), t.claimed_at.is_(None), t.expires_at > now),
                     claimed_at=now)

    def complete(self, uid: UUID, outcome: str) -> None:
        """Persist the caller's observed terminal result once."""
        t = OwnerGrantRecord
        self._change(uid, (t.claimed_at.is_not(None), t.outcome.is_(None)), outcome=outcome)

    def _change(self, uid: UUID, checks: tuple, **fields) -> None:
        """Apply the narrow one-way transition while the enclosing scope owns locks."""
        t = OwnerGrantRecord
        with operation(self._session):
            changed = self._session.execute(update(t).where(
                t.uid == uid, *checks,
            ).values(**fields).returning(t.uid)).scalar_one_or_none()
            if changed is None:
                raise OwnerAuthorizationError()

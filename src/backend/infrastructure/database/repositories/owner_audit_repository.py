"""Append audit entries without committing the surrounding application work."""

from datetime import UTC

from sqlalchemy import insert
from sqlalchemy.orm import Session

from src.backend.domain.owner_audit import AuditEntry, AuditEvent
from src.backend.infrastructure.database.models.owner_audit_record import OwnerAuditRecord
from src.backend.infrastructure.database.repositories._operations import operation


class OwnerAuditRepository:
    """Persist events through the same worker-local Session as security changes."""

    def __init__(self, session: Session) -> None:
        """Bind this adapter to the caller's Session."""
        self._session = session

    def append(self, entry: AuditEntry) -> AuditEvent:
        """Insert one audit row and return the actual database-generated UTC instant."""
        with operation(self._session):
            occurred_at = self._session.execute(
                insert(OwnerAuditRecord).values(
                    uid=entry.uid,
                    kind=entry.kind.value,
                    actor=entry.actor.value,
                    actor_uid=entry.actor_uid,
                    target=entry.target.value,
                    target_uid=entry.target_uid,
                    session_uid=entry.session_uid,
                    operation_uid=entry.operation_uid,
                    outcome=entry.outcome.value,
                    reason=entry.reason.value,
                ).returning(OwnerAuditRecord.occurred_at)
            ).scalar_one()
            return AuditEvent(entry, occurred_at.astimezone(UTC))

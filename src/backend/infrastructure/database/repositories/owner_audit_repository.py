"""Append audit entries without committing the surrounding application work."""

from datetime import UTC
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from src.backend.domain.owner_audit import AuditActor, AuditEntry, AuditEvent, AuditEventKind, AuditOutcome, AuditReason, AuditTarget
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
                    runtime_uid=entry.runtime_uid,
                    machine_uid=entry.machine_uid,
                    authentication_key_uid=entry.authentication_key_uid,
                    machine_certificate_uid=entry.machine_certificate_uid,
                    association_uid=entry.association_uid,
                    runtime_session_uid=entry.runtime_session_uid,
                ).returning(OwnerAuditRecord.occurred_at)
            ).scalar_one()
            return AuditEvent(entry, occurred_at.astimezone(UTC))

    def has_restore_latch(self, operation_uid: UUID, installation_uid: UUID) -> bool:
        """Confirm a single scoped restore event without exposing audit contents."""
        t = OwnerAuditRecord
        with operation(self._session):
            rows = self._session.scalars(select(t.uid).where(
                t.operation_uid == operation_uid, t.kind == AuditEventKind.RESTORE_LATCH.value,
                t.actor == AuditActor.OPERATOR.value, t.target == AuditTarget.INSTALLATION.value,
                t.target_uid == installation_uid, t.outcome == AuditOutcome.SUCCEEDED.value,
                t.reason == AuditReason.RECOVERY_REQUIRED.value,
            ).limit(2)).all()
            return len(rows) == 1

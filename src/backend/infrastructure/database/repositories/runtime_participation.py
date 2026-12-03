"""Expose least-privilege participation persistence in the existing Owner transaction."""
from uuid import UUID
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from src.backend.domain.runtime_presence import ParticipationMode, RuntimeParticipation
from src.backend.infrastructure.database.models.registry_records import RuntimeRecord
from src.backend.infrastructure.database.repositories._operations import operation


class SqlRuntimeParticipation:
    """Use only the confined SQL operation for changes."""

    def __init__(self, db: Session) -> None:
        """Retain the caller's owned SQLAlchemy Session."""
        self._db = db

    def read(self, runtime_uid: UUID) -> RuntimeParticipation | None:
        """Return only exact mode provenance, never proof or Agent content."""
        with operation(self._db):
            row = self._db.execute(select(RuntimeRecord.participation_mode, RuntimeRecord.participation_version,
                RuntimeRecord.participation_owner_operation_uid, RuntimeRecord.participation_changed_at, RuntimeRecord.participation_recovery_uid,
            ).where(RuntimeRecord.uid == runtime_uid)).one_or_none()
            return None if row is None else RuntimeParticipation(ParticipationMode(row[0]), *row[1:])

    def change(self, runtime_uid: UUID, operation_uid: UUID, raw_body: bytes) -> bool:
        """Apply exactly the fresh Owner claim with database-enforced scope and version."""
        with operation(self._db):
            return bool(self._db.scalar(text(
                "SELECT public.lighthouse_set_runtime_participation(:runtime, :operation, :body)"
            ), {"runtime": runtime_uid, "operation": operation_uid, "body": raw_body}))

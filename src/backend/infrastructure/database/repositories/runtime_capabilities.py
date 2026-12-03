"""Persist capability manifests via the narrow, exact Owner SQL mutation."""

from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from src.backend.domain.runtime_capability_manifest import CapabilityPublication, ManifestSubject
from src.backend.infrastructure.database.models.capability_records import CAPABILITY_REVISIONS
from src.backend.infrastructure.database.repositories._operations import operation


class SqlCapabilityManifests:
    """Use the request-owned database session and no direct table write grants."""

    def __init__(self, db: Session) -> None:
        """Retain the session scoped to the protected Owner write."""
        self._db = db

    def publish(self, subject: ManifestSubject, uid: UUID, operation_uid: UUID, raw: bytes,
                canonical_document: bytes) -> CapabilityPublication | None:
        """Apply one exact compare-and-set, then read the immutable public receipt."""
        with operation(self._db):
            revision_uid = self._db.scalar(text(
                "SELECT public.lighthouse_publish_capability_manifest("
                ":kind, :subject, :operation, :raw, :document, :aggregate, :revision)"
            ), dict(kind=subject.value, subject=uid, operation=operation_uid, raw=raw, document=canonical_document,
                    aggregate=uuid4(), revision=uuid4()))
            if revision_uid is None:
                return None
            return self.receipt(operation_uid)

    def receipt(self, operation_uid: UUID) -> CapabilityPublication | None:
        """Read one exact committed operation, without renewing Owner authority."""
        table = CAPABILITY_REVISIONS.c
        with operation(self._db):
            row = self._db.execute(select(table.manifest_uid, table.uid, table.ordinal, table.digest, table.owner_uid,
                table.owner_operation_uid, table.accepting_epoch, table.recorded_at
            ).where(table.owner_operation_uid == operation_uid)).one_or_none()
            return None if row is None else CapabilityPublication(*row)

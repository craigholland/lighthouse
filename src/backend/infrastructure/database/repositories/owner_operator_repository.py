"""PostgreSQL durable operator journal using a caller-owned transaction."""

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from src.backend.domain.owner_operator import OperatorBinding, OperatorOperation
from src.backend.domain.owner_security import DatabaseIdentity, OperatorCapability, SecurityMode
from src.backend.infrastructure.database.models.owner_operator_record import OwnerOperatorRecord
from src.backend.infrastructure.database.repositories._operations import operation


class OwnerOperatorRepository:
    """Serialize the first bootstrap before there is an installation row to lock."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def serialize(self) -> None:
        """Acquire the dedicated transaction-scoped local Owner operator lock."""
        with operation(self._session):
            self._session.execute(text("SELECT pg_catalog.pg_advisory_xact_lock(1279870792, 1)"))

    def read(self, uid: UUID) -> OperatorOperation | None:
        """Read one immutable binding by exact operation ID."""
        with operation(self._session):
            return self._value(self._session.get(OwnerOperatorRecord, uid, populate_existing=True))

    def pending(self) -> OperatorOperation | None:
        """Read the single unfinished operation, if any."""
        with operation(self._session):
            row = self._session.scalar(select(OwnerOperatorRecord).where(OwnerOperatorRecord.committed_at.is_(None))
                                       .execution_options(populate_existing=True))
            return self._value(row)

    def add(self, item: OperatorOperation) -> None:
        """Insert admitted metadata and flush within the existing transaction."""
        binding = item.binding
        with operation(self._session):
            self._session.add(OwnerOperatorRecord(
                uid=binding.operation_uid, installation_uid=binding.installation_uid,
                owner_uid=binding.owner_uid, mode=binding.mode.value, prior_epoch=binding.prior_epoch,
                next_epoch=binding.next_epoch, system_identifier=binding.database.system_identifier,
                database_oid=binding.database.database_oid, issued_at=item.issued_at,
                expires_at=item.capability.expires_at, capability_verifier=item.capability.verifier,
            ))
            self._session.flush()

    @staticmethod
    def _value(row: OwnerOperatorRecord | None) -> OperatorOperation | None:
        if row is None:
            return None
        return OperatorOperation(OperatorBinding(
            row.uid, row.installation_uid, row.owner_uid, row.prior_epoch, row.next_epoch,
            DatabaseIdentity(int(row.system_identifier), row.database_oid), SecurityMode(row.mode),
        ), OperatorCapability(row.capability_verifier, row.expires_at), row.issued_at, row.committed_at)

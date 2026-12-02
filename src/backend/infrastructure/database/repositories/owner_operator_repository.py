"""PostgreSQL durable operator journal using a caller-owned transaction."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from src.backend.domain.errors.owner_security import OwnerHeldOperationError
from src.backend.domain.owner_operator import OperatorBinding, OperatorEnrollment, OperatorOperation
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
            row = self._session.scalar(select(OwnerOperatorRecord).where(OwnerOperatorRecord.committed_at.is_(None),
                                                                      OwnerOperatorRecord.abandoned_at.is_(None))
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

    def enrollment(self, uid: UUID) -> OperatorEnrollment:
        """Read proof state, retaining no ORM reference after the transaction."""
        t = OwnerOperatorRecord
        with operation(self._session):
            row = self._session.execute(select(
                t.registration_challenge, t.registration_expires, t.registration_attempted,
                t.candidate_id, t.candidate_key, t.candidate_count, t.assertion_challenge,
                t.assertion_expires, t.assertion_attempted, t.recovery_code_uid,
            ).where(t.uid == uid)).one_or_none()
            if row is None:
                raise OwnerHeldOperationError()
            return OperatorEnrollment(*row)

    def issue_registration(self, uid: UUID, challenge: bytes, expires: datetime) -> None:
        """Issue precisely one registration challenge per operation."""
        t = OwnerOperatorRecord
        self._transition(uid, t.registration_challenge.is_(None),
                         registration_challenge=challenge, registration_expires=expires)

    def reserve_registration(self, uid: UUID, now: datetime) -> None:
        """Burn the registration attempt before calling the verifier."""
        t = OwnerOperatorRecord
        self._transition(uid, t.registration_attempted.is_(None), t.registration_expires > now,
                         registration_attempted=now)

    def save_candidate(self, uid: UUID, credential_id: bytes, key: bytes, counter: int,
                       assertion: bytes, expires: datetime) -> None:
        """Record the previously verified candidate and its separate assertion challenge."""
        t = OwnerOperatorRecord
        self._transition(uid, t.registration_attempted.is_not(None), t.candidate_id.is_(None),
                         candidate_id=credential_id, candidate_key=key, candidate_count=counter,
                         assertion_challenge=assertion, assertion_expires=expires)

    def reserve_assertion(self, uid: UUID, now: datetime) -> None:
        """Burn one allowed assertion attempt before cryptographic work."""
        t = OwnerOperatorRecord
        self._transition(uid, t.assertion_attempted.is_(None), t.assertion_expires > now,
                         assertion_attempted=now)

    def commit(self, uid: UUID, recovery_uid: UUID, now: datetime) -> None:
        """Record terminal success only with the caller's atomic authority update."""
        t = OwnerOperatorRecord
        self._transition(uid, t.assertion_attempted.is_not(None), t.assertion_expires > now,
                         committed_at=now, recovery_code_uid=recovery_uid)

    def abandon_expired(self, uid: UUID, now: datetime) -> None:
        """Burn the exact expired operation while preserving candidate history."""
        t = OwnerOperatorRecord
        self._transition(uid, t.expires_at <= now, abandoned_at=now)

    def _transition(self, uid: UUID, *predicates, **changes) -> None:
        """Fence terminal or replayed writes with a conditional PostgreSQL update."""
        t = OwnerOperatorRecord
        with operation(self._session):
            changed = self._session.scalar(update(t).where(
                t.uid == uid, t.committed_at.is_(None), t.abandoned_at.is_(None), *predicates,
            ).values(**changes).returning(t.uid))
            if changed is None:
                raise OwnerHeldOperationError()

    @staticmethod
    def _value(row: OwnerOperatorRecord | None) -> OperatorOperation | None:
        if row is None:
            return None
        return OperatorOperation(OperatorBinding(
            row.uid, row.installation_uid, row.owner_uid, row.prior_epoch, row.next_epoch,
            DatabaseIdentity(int(row.system_identifier), row.database_oid), SecurityMode(row.mode),
        ), OperatorCapability(row.capability_verifier, row.expires_at), row.issued_at, row.committed_at, row.abandoned_at)

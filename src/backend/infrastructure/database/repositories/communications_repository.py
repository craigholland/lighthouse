"""Implement the PostgreSQL communications journal within Service-owned scopes."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.backend.domain.communication import DeliveryAttribution, JournalEntry, SubmissionAttribution
from src.backend.domain.errors.messaging import CommunicationDeniedError, MessageConflictError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.message import Envelope, Message, MessageStatus, Participant, ParticipantKind
from src.backend.infrastructure.database.models.communication_records import MessageRecord
from src.backend.infrastructure.database.repositories._operations import operation


def _participant(role_uid: UUID | None) -> Participant:
    """Reconstitute a role or the single local Owner, not a Runtime address."""
    return Participant(ParticipantKind.OWNER) if role_uid is None else Participant(ParticipantKind.PROJECT_ROLE, role_uid)


def _attempt(row: dict) -> DeliveryAttribution:
    """Reconstitute immutable internal evidence from its JSONB representation."""
    return DeliveryAttribution(
        UUID(row["message_uid"]), UUID(row["runtime_uid"]), UUID(row["role_assignment_uid"]),
        UUID(row["correlation_uid"]), datetime.fromisoformat(row["started_datetime"]).astimezone(UTC),
        row["acknowledgement_allowed"],
    )


def _entry(row: MessageRecord) -> JournalEntry:
    """Return native values and normalize PostgreSQL timestamps to UTC."""
    message = Message(
        row.uid, row.project_uid, _participant(row.sender_role_uid), _participant(row.recipient_role_uid),
        row.content, row.created_datetime.astimezone(UTC), row.reply_to_uid,
    )
    envelope = Envelope(
        message, MessageStatus(row.status), row.accepted_datetime.astimezone(UTC),
        row.delivered_datetime.astimezone(UTC) if row.delivered_datetime else None,
        row.read_datetime.astimezone(UTC) if row.read_datetime else None,
    )
    submission = None
    if row.submission_runtime_uid is not None:
        submission = SubmissionAttribution(row.submission_runtime_uid, row.submission_role_assignment_uid)
    return JournalEntry(envelope, submission, tuple(_attempt(item) for item in row.attempts), row.diagnostic)


def _encoded_attempt(attribution: DeliveryAttribution) -> dict[str, object]:
    """Encode only public attribution, not Session tokens or private material."""
    return {
        "message_uid": str(attribution.message_uid),
        "runtime_uid": str(attribution.runtime_uid),
        "role_assignment_uid": str(attribution.role_assignment_uid),
        "correlation_uid": str(attribution.correlation_uid),
        "started_datetime": attribution.started_datetime.isoformat(),
        "acknowledgement_allowed": attribution.acknowledgement_allowed,
    }


class CommunicationsRepository:
    """Keep row locks and ORM values local to the consuming SQL worker's scope."""

    def __init__(self, session: Session) -> None:
        """Retain one explicitly injected worker-local Session."""
        self._session = session

    def _row(self, message_uid: UUID, *, lock: bool = False) -> MessageRecord | None:
        """Load by immutable UID, refreshing a Record when acquiring its lock."""
        stmt = select(MessageRecord).where(MessageRecord.uid == message_uid)
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return self._session.scalar(stmt)

    def get(self, message_uid: UUID, *, for_update: bool = False) -> JournalEntry | None:
        """Read one Message, optionally locking its mutable evidence."""
        with operation(self._session):
            row = self._row(message_uid, lock=for_update)
            return _entry(row) if row is not None else None

    def accept(self, envelope: Envelope, submission: SubmissionAttribution | None) -> Envelope:
        """Insert once and compare exact identity after any conflicting insertion."""
        message = envelope.message
        with operation(self._session):
            statement = insert(MessageRecord).values(
                uid=message.uid, project_uid=message.project_uid, sender_role_uid=message.sender.project_role_uid,
                recipient_role_uid=message.recipient.project_role_uid, content=message.content,
                created_datetime=message.created_datetime, reply_to_uid=message.reply_to_uid,
                status=envelope.status.value, accepted_datetime=envelope.accepted_datetime,
                delivered_datetime=envelope.delivered_datetime, read_datetime=envelope.read_datetime,
                submission_runtime_uid=submission.runtime_uid if submission else None,
                submission_role_assignment_uid=submission.role_assignment_uid if submission else None,
                attempts=[], diagnostic="",
            ).on_conflict_do_nothing(index_elements=[MessageRecord.uid]).returning(MessageRecord.uid)
            if self._session.scalar(statement) is not None:
                return envelope
            row = self._row(message.uid)
            if row is None:
                raise PersistenceError()
            existing = _entry(row).envelope
            if existing.message != message:
                raise MessageConflictError("Message UID already identifies a different Message")
            return existing

    def next_unattempted(self, role_uid: UUID) -> JournalEntry | None:
        """Read the oldest role-specific unattempted PENDING row under lock."""
        with operation(self._session):
            row = self._session.scalar(
                select(MessageRecord).where(
                    MessageRecord.recipient_role_uid == role_uid,
                    MessageRecord.status == MessageStatus.PENDING.value, MessageRecord.attempts == [],
                ).order_by(MessageRecord.accepted_datetime, MessageRecord.uid).limit(1)
                .with_for_update().execution_options(populate_existing=True)
            )
            return _entry(row) if row is not None else None

    def record_handoff(self, attribution: DeliveryAttribution) -> None:
        """Stage original handoff evidence only once in this increment."""
        with operation(self._session):
            row = self._row(attribution.message_uid, lock=True)
            if row is None or row.status != MessageStatus.PENDING.value or row.attempts:
                raise CommunicationDeniedError("Message is no longer eligible for an initial handoff")
            row.attempts = [_encoded_attempt(attribution)]
            self._session.flush()

    def save_envelope(self, envelope: Envelope) -> None:
        """Stage monotonic evidence without mutating original Message fields."""
        with operation(self._session):
            row = self._row(envelope.message.uid, lock=True)
            if row is None:
                raise CommunicationDeniedError("Message evidence is no longer available")
            stored = _entry(row).envelope
            if (stored.message != envelope.message or stored.accepted_datetime != envelope.accepted_datetime
                    or stored.delivered_datetime not in (None, envelope.delivered_datetime)
                    or stored.read_datetime not in (None, envelope.read_datetime)):
                raise CommunicationDeniedError("New evidence does not preserve the retained Message milestones")
            row.status = envelope.status.value
            row.delivered_datetime = envelope.delivered_datetime
            row.read_datetime = envelope.read_datetime
            self._session.flush()

    def conversation(self, project_uid: UUID, participant: Participant | None, limit: int) -> tuple[JournalEntry, ...]:
        """Return the newest bounded Project records in ascending display order."""
        with operation(self._session):
            stmt = select(MessageRecord).where(MessageRecord.project_uid == project_uid)
            if participant is not None:
                role_uid = participant.project_role_uid
                stmt = stmt.where(or_(MessageRecord.sender_role_uid == role_uid, MessageRecord.recipient_role_uid == role_uid))
            rows = tuple(self._session.scalars(
                stmt.order_by(MessageRecord.accepted_datetime.desc(), MessageRecord.uid.desc()).limit(limit),
            ))
            return tuple(_entry(row) for row in reversed(rows))

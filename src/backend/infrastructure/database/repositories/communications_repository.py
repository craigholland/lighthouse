"""Implement the PostgreSQL communications journal within Service-owned scopes."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, or_, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.communication import DeliveryAttribution, JournalChange, JournalPage, HandoffOutcome, JournalEntry, SubmissionAttribution
from src.backend.domain.errors.messaging import CommunicationDeniedError, ConversationResetRequiredError, MessageConflictError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.message import Envelope, Message, MessageStatus, Participant, ParticipantKind
from src.backend.infrastructure.database.models.communication_records import MessageRecord
from src.backend.infrastructure.database.repositories._operations import operation


def _participant(role_uid: UUID | None) -> Participant:
    """Reconstitute a role or the single local Owner, not a Runtime address."""
    return Participant(ParticipantKind.OWNER) if role_uid is None else Participant(ParticipantKind.PROJECT_ROLE, role_uid)


def _optional_time(value: str | None) -> datetime | None:
    """Read optional UTC retry timestamps from journal metadata."""
    return datetime.fromisoformat(value).astimezone(UTC) if value else None


def _attempt(row: dict) -> DeliveryAttribution:
    """Reconstitute immutable internal evidence from its JSONB representation."""
    return DeliveryAttribution(
        UUID(row["message_uid"]), UUID(row["runtime_uid"]), UUID(row["role_assignment_uid"]),
        UUID(row["correlation_uid"]), datetime.fromisoformat(row["started_datetime"]).astimezone(UTC),
        row["acknowledgement_allowed"],
        idempotent_acceptance=row.get("idempotent_acceptance", False),
        outcome=HandoffOutcome(row.get("outcome", HandoffOutcome.UNCERTAIN)),
        offer_count=row.get("offer_count", 1),
        last_offered_datetime=_optional_time(row.get("last_offered_datetime")),
        retry_after_datetime=_optional_time(row.get("retry_after_datetime")),
        retry_requested=row.get("retry_requested", False),
        host_context_ref=row.get("host_context_ref", ""),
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
        "idempotent_acceptance": attribution.idempotent_acceptance,
        "outcome": attribution.outcome.value,
        "offer_count": attribution.offer_count,
        "last_offered_datetime": (attribution.last_offered_datetime.isoformat()
                                  if attribution.last_offered_datetime else None),
        "retry_after_datetime": (attribution.retry_after_datetime.isoformat()
                                 if attribution.retry_after_datetime else None),
        "retry_requested": attribution.retry_requested,
        "host_context_ref": attribution.host_context_ref,
    }


def _preserves_attempts(
    old: tuple[DeliveryAttribution, ...], new: tuple[DeliveryAttribution, ...], uid: UUID,
) -> bool:
    """Check claim/count progression without changing the original attribution."""
    last = new[-1]
    if last.message_uid != uid:
        return False
    if len(new) == len(old) + 1:
        return new[:-1] == old and (
            (not old and last.offer_count == 1)
            or (bool(old) and old[-1].outcome is HandoffOutcome.NOT_ACCEPTED
                and last.offer_count == old[-1].offer_count + 1
                and all(item.correlation_uid != last.correlation_uid for item in old))
        )
    if len(new) != len(old) or new[:-1] != old[:-1]:
        return False
    prior = old[-1]
    return (
        (last.runtime_uid, last.role_assignment_uid, last.correlation_uid, last.started_datetime,
         last.acknowledgement_allowed, last.idempotent_acceptance, last.host_context_ref)
        == (prior.runtime_uid, prior.role_assignment_uid, prior.correlation_uid, prior.started_datetime,
            prior.acknowledgement_allowed, prior.idempotent_acceptance, prior.host_context_ref)
        and last.offer_count in (prior.offer_count, prior.offer_count + 1)
    )


class CommunicationsRepository:
    """Keep row locks and ORM values local to the consuming SQL worker's scope."""

    def __init__(self, session: Session) -> None:
        """Retain one explicitly injected worker-local Session."""
        self._session = session

    def serialize_changes(self) -> None:
        """Take the database's journal-write lock before any Message row locks.

        The fixed key is local to lighthousedb and one installed Node. PostgreSQL
        releases this native transaction lock only on commit/rollback; no Python
        worker, external delivery or notification wait owns it beyond that scope.
        """
        with operation(self._session):
            self._session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": 0x4C484A4E4C})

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
                raise MessageConflictError(error_messages.MESSAGE_UID_ALREADY_IDENTIFIES_A_DIFFERENT_MESSAGE)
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
                raise CommunicationDeniedError(error_messages.MESSAGE_IS_NO_LONGER_ELIGIBLE_FOR_AN_INITIAL_HANDOFF)
            row.attempts = [_encoded_attempt(attribution)]
            row.change_revision = self._next_revision()
            self._session.flush()

    def pending(
        self, role_uid: UUID, limit: int = 100, *, after: tuple[datetime, UUID] | None = None,
    ) -> tuple[JournalEntry, ...]:
        """Lock one role's next page by the exclusive acceptance key."""
        with operation(self._session):
            stmt = select(MessageRecord).where(MessageRecord.recipient_role_uid == role_uid,
                                                MessageRecord.status == MessageStatus.PENDING.value)
            if after is not None:
                stmt = stmt.where(tuple_(MessageRecord.accepted_datetime, MessageRecord.uid) > after)
            stmt = (stmt.order_by(MessageRecord.accepted_datetime, MessageRecord.uid).limit(limit)
                    .with_for_update().execution_options(populate_existing=True))
            return tuple(_entry(row) for row in self._session.scalars(stmt))

    def pending_recovery(self, limit: int = 100) -> tuple[JournalEntry, ...]:
        """Read a bounded recovery page without changing durable responsibility."""
        with operation(self._session):
            stmt = (select(MessageRecord).where(MessageRecord.status == MessageStatus.PENDING.value,
                                                MessageRecord.recipient_role_uid.is_not(None))
                    .order_by(MessageRecord.accepted_datetime, MessageRecord.uid).limit(limit))
            return tuple(_entry(row) for row in self._session.scalars(stmt))

    def save_delivery(self, entry: JournalEntry) -> None:
        """Stage operational metadata only on a matching locked pending record."""
        with operation(self._session):
            row = self._row(entry.envelope.message.uid, lock=True)
            if row is None:
                raise CommunicationDeniedError(error_messages.PENDING_MESSAGE_IS_NO_LONGER_AVAILABLE)
            stored = _entry(row)
            if (stored.envelope.status is not MessageStatus.PENDING or stored.envelope != entry.envelope
                    or stored.submission != entry.submission or not entry.attempts
                    or not _preserves_attempts(stored.attempts, entry.attempts, entry.envelope.message.uid)):
                raise CommunicationDeniedError(error_messages.DELIVERY_METADATA_DOES_NOT_PRESERVE_THE_PENDING_MESSAGE)
            if (stored.attempts, stored.diagnostic) == (entry.attempts, entry.diagnostic):
                return
            row.change_revision = self._next_revision()
            row.attempts = [_encoded_attempt(attempt) for attempt in entry.attempts]
            row.diagnostic = entry.diagnostic
            self._session.flush()

    def save_envelope(self, envelope: Envelope) -> None:
        """Stage monotonic evidence without mutating original Message fields."""
        with operation(self._session):
            row = self._row(envelope.message.uid, lock=True)
            if row is None:
                raise CommunicationDeniedError(error_messages.MESSAGE_EVIDENCE_IS_NO_LONGER_AVAILABLE)
            stored = _entry(row).envelope
            if (stored.message != envelope.message or stored.accepted_datetime != envelope.accepted_datetime
                    or stored.delivered_datetime not in (None, envelope.delivered_datetime)
                    or stored.read_datetime not in (None, envelope.read_datetime)):
                raise CommunicationDeniedError(error_messages.NEW_EVIDENCE_DOES_NOT_PRESERVE_THE_RETAINED_MESSAGE_MILESTONES)
            if stored == envelope:
                return
            row.change_revision = self._next_revision()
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

    def _next_revision(self) -> int:
        """Assign one revision inside the admission scope's native journal lock."""
        return self._session.execute(text("SELECT nextval('public.message_change_revision_seq')")).scalar_one()

    def changes(
        self, project_uid: UUID, participant: Participant | None, after_revision: int, limit: int,
    ) -> JournalPage:
        """Replay bounded current rows through a committed Project high-water."""
        record = MessageRecord
        with operation(self._session):
            high = self._session.scalar(select(func.coalesce(func.max(record.change_revision), 0))
                                        .where(record.project_uid == project_uid))
            if after_revision > high:
                raise ConversationResetRequiredError(error_messages.CONVERSATION_REVISION_IS_BEYOND_RETAINED_HISTORY)
            query = select(record).where(record.project_uid == project_uid,
                                         record.change_revision > after_revision, record.change_revision <= high)
            if participant is not None:
                role = participant.project_role_uid
                query = query.where(or_(record.sender_role_uid == role, record.recipient_role_uid == role))
            rows = tuple(self._session.scalars(query.order_by(record.change_revision).limit(limit + 1)
                                               .execution_options(populate_existing=True)))
            more = len(rows) > limit
            changes = tuple(JournalChange(row.change_revision, _entry(row)) for row in rows[:limit])
            return JournalPage(changes, changes[-1].revision if more else high, more)

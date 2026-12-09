"""Translate communications values without passing generated bindings inward."""

from datetime import UTC, datetime
from uuid import UUID

from google.protobuf.timestamp_pb2 import Timestamp
from lighthouse.common.v1 import communication_pb2 as wire

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.communication import DeliveryDisposition, DeliveryOffer, JournalEntry
from src.backend.domain.message import Envelope, Message, Participant, ParticipantKind
from src.backend.domain.project_role import ProjectRole
from src.backend.domain.role_assignment import RoleAssignment
from src.backend.services.models.communications import MAX_REQUEST_BYTES, MAX_RESPONSE_BYTES, MessageDraft


SERVER_SIZES = (("grpc.max_receive_message_length", MAX_REQUEST_BYTES),
                ("grpc.max_send_message_length", MAX_RESPONSE_BYTES))
CLIENT_SIZES = (("grpc.max_send_message_length", MAX_REQUEST_BYTES),
                ("grpc.max_receive_message_length", MAX_RESPONSE_BYTES))


def identity(value: str) -> UUID:
    """Parse one canonical UUID from external wire text."""
    result = UUID(value)
    if str(result) != value:
        raise ValueError(error_messages.ID_NOT_CANONICAL)
    return result


def stamp(value: datetime) -> Timestamp:
    """Translate a native aware datetime to a standard wire timestamp."""
    result = Timestamp()
    result.FromDatetime(value)
    return result


def _when(value: Timestamp) -> datetime:
    """Reject unrepresentable sub-microsecond input instead of aliasing retries."""
    if value.nanos % 1000:
        raise ValueError(error_messages.TIMESTAMP_PRECISION_EXCEEDED)
    return value.ToDatetime(tzinfo=UTC)


def _native_participant(value: wire.Participant) -> Participant:
    """Validate the oneof; a missing reference does not imply Owner."""
    kind = value.WhichOneof("reference")
    if kind == "owner":
        return Participant(ParticipantKind.OWNER)
    if kind == "project_role_uid":
        return Participant(ParticipantKind.PROJECT_ROLE, identity(value.project_role_uid))
    raise ValueError(error_messages.COMM_PARTICIPANT_MISSING)


def _wire_participant(value: Participant) -> wire.Participant:
    """Expose role addressing only; never a Runtime or RoleAssignment UID."""
    if value.kind is ParticipantKind.OWNER:
        return wire.Participant(owner=wire.Owner())
    return wire.Participant(project_role_uid=str(value.project_role_uid))


def read_draft(value: wire.MessageDraft) -> MessageDraft:
    """Validate externally supplied draft fields before a Service call."""
    return MessageDraft(
        project_uid=identity(value.project_uid), recipient=_native_participant(value.recipient),
        content=value.content, reply_to_uid=identity(value.reply_to_uid) if value.HasField("reply_to_uid") else None,
    )


def read_message(value: wire.Message) -> Message:
    """Preserve all immutable fields for confirmed acceptance and exact retry."""
    if not value.HasField("created_datetime"):
        raise ValueError(error_messages.MSG_TIME_REQUIRED)
    return Message(
        identity(value.uid), identity(value.project_uid), _native_participant(value.sender),
        _native_participant(value.recipient), value.content, _when(value.created_datetime),
        identity(value.reply_to_uid) if value.HasField("reply_to_uid") else None,
    )


def write_message(value: Message) -> wire.Message:
    """Serialize the seven immutable fields and preserve optional reply presence."""
    result = wire.Message(
        uid=str(value.uid), project_uid=str(value.project_uid), sender=_wire_participant(value.sender),
        recipient=_wire_participant(value.recipient), content=value.content, created_datetime=stamp(value.created_datetime),
    )
    if value.reply_to_uid is not None:
        result.reply_to_uid = str(value.reply_to_uid)
    return result


def write_envelope(value: Envelope) -> wire.Envelope:
    """Serialize authoritative evidence without converting absence to a timestamp."""
    result = wire.Envelope(
        message=write_message(value.message), status=wire.MessageStatus.Value("MESSAGE_STATUS_" + value.status.value),
        accepted_datetime=stamp(value.accepted_datetime),
    )
    if value.delivered_datetime is not None:
        result.delivered_datetime.CopyFrom(stamp(value.delivered_datetime))
    if value.read_datetime is not None:
        result.read_datetime.CopyFrom(stamp(value.read_datetime))
    return result


def write_role(value: ProjectRole) -> wire.ProjectRole:
    """Translate role definition only, omitting all occupancy and Runtime facts."""
    return wire.ProjectRole(
        uid=str(value.uid), project_uid=str(value.project_uid), name=value.name,
        description=value.description, responsibilities=value.responsibilities, permissions=sorted(value.permissions),
    )


def write_assignment(value: RoleAssignment) -> wire.RoleAssignment:
    """Translate retained occupancy for authenticated Owner inspection only."""
    result = wire.RoleAssignment(
        uid=str(value.uid), project_role_uid=str(value.project_role_uid), runtime_uid=str(value.runtime_uid),
        assigned_datetime=stamp(value.assigned_datetime),
    )
    if value.released_datetime is not None:
        result.released_datetime.CopyFrom(stamp(value.released_datetime))
    return result


def write_entry(value: JournalEntry) -> wire.OwnerJournalEntry:
    """Translate full Owner-inspection evidence, never trimming attribution."""
    result = wire.OwnerJournalEntry(envelope=write_envelope(value.envelope), diagnostic=value.diagnostic)
    if value.submission is not None:
        result.submission.runtime_uid = str(value.submission.runtime_uid)
        result.submission.role_assignment_uid = str(value.submission.role_assignment_uid)
    for attempt in value.attempts:
        projected = result.attempts.add(
            message_uid=str(attempt.message_uid), runtime_uid=str(attempt.runtime_uid),
            role_assignment_uid=str(attempt.role_assignment_uid), correlation_uid=str(attempt.correlation_uid),
            started_datetime=stamp(attempt.started_datetime), acknowledgement_allowed=attempt.acknowledgement_allowed,
            idempotent_acceptance=attempt.idempotent_acceptance,
            outcome=wire.HandoffOutcome.Value("HANDOFF_OUTCOME_" + attempt.outcome.value),
            offer_count=attempt.offer_count, retry_requested=attempt.retry_requested,
            host_context_ref=attempt.host_context_ref, disposition=_write_disposition(attempt.disposition),
        )
        if attempt.last_offered_datetime is not None:
            projected.last_offered_datetime.CopyFrom(stamp(attempt.last_offered_datetime))
        projected.retry_after_datetime.CopyFrom(stamp(attempt.retry_time()))
    return result


def _write_disposition(value: DeliveryDisposition) -> int:
    """Translate only explicit new input as permission to dispatch."""
    return (wire.DELIVERY_DISPOSITION_NEW_INPUT if value is DeliveryDisposition.NEW_INPUT
            else wire.DELIVERY_DISPOSITION_EVIDENCE_ONLY)


def read_offer(value: wire.DeliveryOffer) -> DeliveryOffer:
    """Decode role-addressed input, treating missing or unknown disposition conservatively."""
    disposition = (DeliveryDisposition.NEW_INPUT if value.disposition == wire.DELIVERY_DISPOSITION_NEW_INPUT
                   else DeliveryDisposition.EVIDENCE_ONLY)
    return DeliveryOffer(read_message(value.message), identity(value.correlation_uid), value.offer_count, disposition)


def write_offer(value: DeliveryOffer) -> wire.DeliveryOffer:
    """Expose a role-addressed handoff and integration metadata, not attribution."""
    return wire.DeliveryOffer(message=write_message(value.message), correlation_uid=str(value.correlation_uid),
                              offer_count=value.offer_count, disposition=_write_disposition(value.disposition))

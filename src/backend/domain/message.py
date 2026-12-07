"""Own immutable role-addressed Messages and monotonic local delivery evidence."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import MessageInvariantError


def require_utc(value: datetime) -> None:
    """Reject a naive or non-UTC domain timestamp without silently converting it."""
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise MessageInvariantError(error_messages.COMMUNICATION_TIMESTAMPS_MUST_BE_TIMEZONE_AWARE_UTC)


class ParticipantKind(StrEnum):
    """The only ordinary Project communication participants."""

    OWNER = "OWNER"
    PROJECT_ROLE = "PROJECT_ROLE"


@dataclass(frozen=True, slots=True)
class Participant:
    """A single local Owner or ProjectRole reference, never a Runtime address.

    Attributes:
        kind: Owner or role vocabulary; an Owner has no independent identity here.
        project_role_uid: Required only for a role; its Project is checked by Services.
    """

    kind: ParticipantKind
    project_role_uid: UUID | None = None

    def __post_init__(self) -> None:
        """Keep Owner references unqualified and role references explicit."""
        if ((self.kind is ParticipantKind.OWNER and self.project_role_uid is not None)
                or (self.kind is ParticipantKind.PROJECT_ROLE and self.project_role_uid is None)
                or not isinstance(self.kind, ParticipantKind)):
            raise MessageInvariantError(error_messages.PARTICIPANT_MUST_IDENTIFY_OWNER_OR_ONE_PROJECTROLE)


class MessageStatus(StrEnum):
    """Authoritative local milestones; diagnostics never add delivery states."""

    PENDING = "PENDING"
    DELIVERED = "DELIVERED"
    READ = "READ"


@dataclass(frozen=True, slots=True)
class Message:
    """The complete immutable communication retained across retries and routing.

    UUID/time are application-generated before submission. Equality covers all
    seven fields, including participants, Project and optional reply correlation.
    A value is not durably accepted until its Envelope transaction commits.
    """

    uid: UUID
    project_uid: UUID
    sender: Participant
    recipient: Participant
    content: str
    created_datetime: datetime
    reply_to_uid: UUID | None = None

    def __post_init__(self) -> None:
        """Require UTC and the approved Owner/role communication paths."""
        require_utc(self.created_datetime)
        if self.sender.kind is ParticipantKind.OWNER and self.recipient.kind is ParticipantKind.OWNER:
            raise MessageInvariantError(error_messages.OWNER_TO_OWNER_PROJECT_MESSAGING_IS_UNSUPPORTED)


@dataclass(slots=True)
class Envelope:
    """Mutable evidence for one fixed Message, with no independent identity.

    Construct/reconstitute with consistent milestones. Call mark_delivered or
    mark_read to advance; direct replacement of fields is prohibited. Repeated
    or late lower-milestone evidence preserves established times. Services use
    Node-observed UTC times after validating the supporting evidence.
    """

    message: Message
    status: MessageStatus
    accepted_datetime: datetime
    delivered_datetime: datetime | None = None
    read_datetime: datetime | None = None

    def __setattr__(self, name: str, value: object) -> None:
        """Allow construction; protect the fixed Message and domain transitions."""
        if hasattr(self, name):
            raise MessageInvariantError(error_messages.USE_ENVELOPE_MILESTONE_METHODS_ITS_MESSAGE_IS_FIXED)
        object.__setattr__(self, name, value)

    def __delattr__(self, name: str) -> None:
        """Keep ordinary deletion from removing a milestone or unfixing the Message."""
        raise MessageInvariantError(error_messages.ENVELOPE_FIELDS_CANNOT_BE_DELETED)

    def __post_init__(self) -> None:
        """Reject inconsistent reconstituted status or chronological evidence."""
        require_utc(self.accepted_datetime)
        for at in (self.delivered_datetime, self.read_datetime):
            if at is not None:
                require_utc(at)
                if at < self.accepted_datetime:
                    raise MessageInvariantError(error_messages.RECEIPT_CANNOT_PREDATE_NODE_ACCEPTANCE)
        expected = (MessageStatus.READ if self.read_datetime is not None else
                    MessageStatus.DELIVERED if self.delivered_datetime is not None else MessageStatus.PENDING)
        if (self.status is not expected
                or (self.read_datetime is not None and self.delivered_datetime is None)
                or (self.read_datetime is not None and self.read_datetime < self.delivered_datetime)):
            raise MessageInvariantError(error_messages.ENVELOPE_STATUS_AND_MILESTONE_TIMESTAMPS_DISAGREE)

    def mark_delivered(self, at: datetime) -> None:
        """Record supported recipient acceptance once without regressing READ."""
        require_utc(at)
        if self.delivered_datetime is not None:
            return
        if at < self.accepted_datetime:
            raise MessageInvariantError(error_messages.DELIVERY_CANNOT_PREDATE_NODE_ACCEPTANCE)
        object.__setattr__(self, "delivered_datetime", at)
        object.__setattr__(self, "status", MessageStatus.DELIVERED)

    def mark_read(self, at: datetime) -> None:
        """Record explicit consumption, establishing delivery too when necessary."""
        require_utc(at)
        if self.read_datetime is not None:
            return
        if at < (self.delivered_datetime or self.accepted_datetime):
            raise MessageInvariantError(error_messages.READ_CANNOT_PREDATE_ESTABLISHED_DELIVERY)
        self.mark_delivered(at)
        object.__setattr__(self, "read_datetime", at)
        object.__setattr__(self, "status", MessageStatus.READ)

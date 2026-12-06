"""Own lightweight journal attribution and host handoff values, not new entities."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from src.backend.domain.message import Envelope, Message


class ReceiptMilestone(StrEnum):
    """Evidence supplied by a recipient; durable acceptance is not a new status."""

    DELIVERED = "DELIVERED"
    READ = "READ"


@dataclass(frozen=True, slots=True)
class SubmissionAttribution:
    """Internal originating Runtime/assignment facts, absent for Owner submission."""

    runtime_uid: UUID
    role_assignment_uid: UUID


@dataclass(frozen=True, slots=True)
class DeliveryAttribution:
    """Journal metadata retained before a handoff, including after assignment closure.

    correlation_uid identifies an input attempt, not a separate persistent entity.
    The permission fact limits later evidence to this previously admitted attempt;
    it never grants current Project authority to a former occupant.
    """

    message_uid: UUID
    runtime_uid: UUID
    role_assignment_uid: UUID
    correlation_uid: UUID
    started_datetime: datetime
    acknowledgement_allowed: bool


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """A native snapshot of one journal record; attribution is Owner/internal only.

    Attempts are immutable metadata values within existing Message persistence,
    not repositories/entities of their own. Unresolved attempts prevent the first
    slice from automatically re-handing a Message to any occupant.
    """

    envelope: Envelope
    submission: SubmissionAttribution | None = None
    attempts: tuple[DeliveryAttribution, ...] = ()
    diagnostic: str = ""


@dataclass(frozen=True, slots=True)
class DeliveryOffer:
    """Runtime-facing input with role addressing and opaque receipt correlation.

    No other Runtime, Agent, Machine or assignment identity crosses this boundary.
    It is a handoff value, not evidence that the recipient accepted it.
    """

    message: Message
    correlation_uid: UUID


@dataclass(frozen=True, slots=True)
class HostReceipt:
    """Explicit host acceptance/consumption evidence for one offered Message.

    A gateway returns None for an uncertain result. A transport response, queued
    tool call or unrelated Agent reply cannot construct authoritative evidence.
    """

    message_uid: UUID
    correlation_uid: UUID
    milestone: ReceiptMilestone

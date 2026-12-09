"""Own lightweight journal attribution and host handoff values, not new entities."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from src.backend.domain.message import Envelope, Message


class ReceiptMilestone(StrEnum):
    """Evidence supplied by a recipient; durable acceptance is not a new status."""

    DELIVERED = "DELIVERED"
    READ = "READ"


class HandoffOutcome(StrEnum):
    """Host outcome metadata, never an additional MessageStatus.

    UNCERTAIN includes an outstanding handoff. Only positive recipient evidence
    advances the Envelope. Permanent non-acceptance remains PENDING for review.
    """

    UNCERTAIN = "UNCERTAIN"
    NOT_ACCEPTED = "NOT_ACCEPTED"
    PERMANENT_FAILURE = "PERMANENT_FAILURE"


class DeliveryDisposition(StrEnum):
    """Node decision to send new host input or only inspect retained evidence."""

    NEW_INPUT = "NEW_INPUT"
    EVIDENCE_ONLY = "EVIDENCE_ONLY"


HANDOFF_TIMEOUT_SECONDS = 120
AUTOMATIC_OFFER_LIMIT = 3


@dataclass(frozen=True, slots=True)
class SubmissionAttribution:
    """Internal originating Runtime/assignment facts, absent for Owner submission."""

    runtime_uid: UUID
    role_assignment_uid: UUID


@dataclass(frozen=True, slots=True)
class DeliveryAttribution:
    """Journal metadata retained before a handoff, including after assignment closure.

    correlation_uid identifies an input attempt, not a separate persistent entity.
    The permission fact limits explicit Agent acknowledgements to this admitted
    attempt. Native host delivery confirmation separately matches the attempt;
    neither path grants current Project authority to a former occupant.
    """

    message_uid: UUID
    runtime_uid: UUID
    role_assignment_uid: UUID
    correlation_uid: UUID
    started_datetime: datetime
    acknowledgement_allowed: bool
    idempotent_acceptance: bool = False
    outcome: HandoffOutcome = HandoffOutcome.UNCERTAIN
    offer_count: int = 1
    last_offered_datetime: datetime | None = None
    retry_after_datetime: datetime | None = None
    retry_requested: bool = False
    host_context_ref: str = ""
    disposition: DeliveryDisposition = DeliveryDisposition.EVIDENCE_ONLY

    @property
    def refused_new_input(self) -> bool:
        """Recognize definitive refusal of a previously authorized input."""
        return self.disposition is DeliveryDisposition.NEW_INPUT and self.outcome is HandoffOutcome.NOT_ACCEPTED

    def retry_time(self) -> datetime:
        """Return the finite outstanding-handoff deadline or reported backoff."""
        return self.retry_after_datetime or (
            (self.last_offered_datetime or self.started_datetime) + timedelta(seconds=HANDOFF_TIMEOUT_SECONDS)
        )

    def can_retry(
        self, when: datetime, runtime_uid: UUID, assignment_uid: UUID,
        *, idempotent_acceptance: bool, host_context_ref: str = "", manual: bool = False,
    ) -> bool:
        """Permit elapsed safe retries; manual requests never override safety.

        Known non-acceptance may follow the role. Uncertainty requires the same
        Runtime, assignment and nonempty retained host context, plus retained and
        current integration guarantees. Each Owner request permits one safe offer;
        it is consumed by that offer, and does not reset the automatic budget.
        """
        return when >= self.retry_time() and not self.requires_review(
            runtime_uid, assignment_uid, idempotent_acceptance=idempotent_acceptance,
            host_context_ref=host_context_ref, manual=manual,
        )

    def requires_review(
        self, runtime_uid: UUID, assignment_uid: UUID, *, idempotent_acceptance: bool,
        host_context_ref: str = "", manual: bool = False,
    ) -> bool:
        """Distinguish bypassable review work from an ordinary FIFO retry wait.

        An otherwise safe outstanding/backoff wait blocks this role until its
        retry time. Review-required work may be bypassed by subsequent Messages.
        A manual request can extend only the budget, never the safety conditions.
        """
        if self.outcome is HandoffOutcome.PERMANENT_FAILURE:
            return True
        if self.offer_count >= AUTOMATIC_OFFER_LIMIT and not (manual or self.retry_requested):
            return True
        return not self.refused_new_input and not (
            self.idempotent_acceptance and idempotent_acceptance
            and self.runtime_uid == runtime_uid and self.role_assignment_uid == assignment_uid
            and bool(self.host_context_ref) and self.host_context_ref == host_context_ref
        )

    def reported(self, outcome: HandoffOutcome, when: datetime) -> "DeliveryAttribution":
        """Retain correlation and use small fixed delays for reported host outcomes.

        Services validate authority/correlation and ignore reports after positive
        delivery. The outcome is integration evidence, not a raw host exception.
        """
        if self.outcome is HandoffOutcome.PERMANENT_FAILURE:
            return self
        delay = (5, 15, 60)[min(max(self.offer_count - 1, 0), 2)]
        after = when + timedelta(seconds=delay)
        if outcome is HandoffOutcome.UNCERTAIN:
            after = max(after, self.retry_time())
        return replace(self, outcome=outcome, retry_after_datetime=after,
                       retry_requested=False)

    def reoffered(self, when: datetime) -> "DeliveryAttribution":
        """Reoffer the original input identity for evidence inspection only.

        Call after can_retry and fresh authority checks. A different occupant may
        receive new attribution only following definitive non-acceptance.
        """
        return replace(self, outcome=HandoffOutcome.UNCERTAIN, offer_count=self.offer_count + 1,
                       disposition=DeliveryDisposition.EVIDENCE_ONLY, last_offered_datetime=when,
                       retry_after_datetime=when + timedelta(seconds=HANDOFF_TIMEOUT_SECONDS),
                       retry_requested=False)


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """A native snapshot of one journal record; attribution is Owner/internal only.

    Attempts are immutable metadata values within existing Message persistence,
    not repositories/entities of their own. Uncertain retries require the original
    Runtime, assignment and retained context with declared idempotent acceptance;
    they never automatically transfer to a replacement occupant.
    """

    envelope: Envelope
    submission: SubmissionAttribution | None = None
    attempts: tuple[DeliveryAttribution, ...] = ()
    diagnostic: str = ""


@dataclass(frozen=True, slots=True)
class JournalChange:
    """Latest retained record at a commit-ordered revision, not a durable event."""

    revision: int
    entry: JournalEntry


@dataclass(frozen=True, slots=True)
class JournalPage:
    """Bounded upserts and an exclusive replay boundary within one journal view."""

    changes: tuple[JournalChange, ...]
    next_revision: int
    has_more: bool


@dataclass(frozen=True, slots=True)
class DeliveryOffer:
    """Runtime-facing input with role addressing and opaque receipt correlation.

    No other Runtime, Agent, Machine or assignment identity crosses this boundary.
    It is a handoff value, not evidence that the recipient accepted it.
    """

    message: Message
    correlation_uid: UUID
    # Transient integration bookkeeping, excluded from retained Agent input.
    offer_count: int = 1
    disposition: DeliveryDisposition = DeliveryDisposition.EVIDENCE_ONLY


@dataclass(frozen=True, slots=True)
class HostReceipt:
    """Explicit host acceptance/consumption evidence for one offered Message.

    A gateway returns None for an uncertain result. A transport response, queued
    tool call or unrelated Agent reply cannot construct authoritative evidence.
    """

    message_uid: UUID
    correlation_uid: UUID
    milestone: ReceiptMilestone

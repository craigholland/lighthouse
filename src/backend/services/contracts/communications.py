"""Define consumed journal, queue and supported host input capabilities."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.communication import (
    DeliveryAttribution, DeliveryOffer, HostReceipt, JournalEntry, SubmissionAttribution,
)
from src.backend.domain.message import Envelope, Participant


class CommunicationsJournal(Protocol):
    """Node-owned PostgreSQL writes, sharing the injected TransactionManager.

    MessagingService owns acceptance/evidence; DeliveryService owns handoff;
    ConversationService owns visibility. MVP-04B supplies SQLAlchemy/Alembic and
    narrow grants. No autonomous commit, external I/O or new outbox/Attempt table.
    Genuine absence returns None; failures raise PersistenceError, preserving an
    uncertain commit rather than claiming non-acceptance.
    """

    def get(self, message_uid: UUID, *, for_update: bool = False) -> JournalEntry | None:
        """Read one record, optionally locking its Node-owned row until scope exit."""
        ...

    def accept(self, envelope: Envelope, submission: SubmissionAttribution | None) -> Envelope:
        """Atomically insert or return an exactly equal immutable Message's state.

        UID equality covers all seven Message fields, never just content. Raise
        MessageConflictError on differing reuse. Concurrent identical insertion
        returns the existing Envelope without changing attribution or timestamps.
        """
        ...

    def next_unattempted(self, role_uid: UUID) -> JournalEntry | None:
        """Lock the oldest eligible PENDING row for this role by acceptance order.

        Exclude records with any handoff metadata in this initial slice; uncertainty
        is never blindly repeated or redirected. An unavailable role does not hold
        a global queue lock. MVP-05 extends ordinary retry/recovery eligibility.
        """
        ...

    def record_handoff(self, attribution: DeliveryAttribution) -> None:
        """Stage metadata on the locked PENDING record before any host I/O.

        Retain all earlier correlation/Runtime/closed-assignment facts. Refuse a
        concurrent or already-progressed claim with CommunicationDeniedError.
        Successful outer commit is required before returning a DeliveryOffer.
        """
        ...

    def save_envelope(self, envelope: Envelope) -> None:
        """Stage only mutable milestones on a locked record, preserving its Message.

        Never erase history or regress established timestamps. The caller supplies
        the unchanged Message obtained through get(for_update=True).
        """
        ...

    def conversation(self, project_uid: UUID, participant: Participant | None, limit: int) -> tuple[JournalEntry, ...]:
        """Read newest accepted records deterministically, returning them oldest first.

        None selects Owner inspection; otherwise include only Messages sent by or
        addressed to the exact role. Bound to limit; no streaming/catch-up contract
        is claimed before MVP-07. Include inactive Project history for the Owner.
        """
        ...


class MessageQueue(Protocol):
    """Transient Redis Stream hints consumed after MessagingService commits.

    MVP-04B enqueues only UID references. Delivery takes current authority and
    responsibility from PostgreSQL; Redis loss never deletes accepted history.
    MVP-05 completes reconstruction/consumption. No duplicate persistent payload.
    """

    def offer(self, message_uid: UUID) -> None:
        """Add a UID hint outside SQL; raise DeliveryUnavailableError on Redis failure."""
        ...


class RuntimeGateway(Protocol):
    """Supported input boundary consumed by deliver_to_host's native adapter loop.

    MVP-04B implements the manually started Codex gateway using official local
    App Server stdio. It owns a dedicated retained context, not Node business
    policy or another authenticated Lighthouse Session. No GUI/terminal scraping.
    """

    def accept(self, offer: DeliveryOffer) -> HostReceipt | None:
        """Accept one immutable input or return None when acceptance is uncertain.

        Establish DELIVERED only from the intended context's supported input
        evidence, never turn/start success alone. READ requires explicit active
        consumption. Recognize the Message UID deterministically from retained
        host history, including ordinary restart; never use model memory. If that
        cannot be established, retain uncertainty rather than repeat input. Raise
        DeliveryUnavailableError only for established pre-handoff unavailability.
        """
        ...

"""Define consumed journal, queue and supported host input capabilities."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.communication import (
    DeliveryAttribution, DeliveryOffer, HostReceipt, JournalEntry, JournalPage, SubmissionAttribution,
)
from src.backend.domain.message import Envelope, Participant


class CommunicationsJournal(Protocol):
    """Node-owned PostgreSQL writes, sharing the injected TransactionManager.

    MessagingService owns acceptance/evidence; DeliveryService owns handoff;
    ConversationService owns visibility. Infrastructure supplies SQLAlchemy/Alembic and
    narrow grants. No autonomous commit, external I/O or new outbox/Attempt table.
    Genuine absence returns None; failures raise PersistenceError, preserving an
    uncertain commit rather than claiming non-acceptance.
    """

    def serialize_changes(self) -> None:
        """Serialize this short journal-write transaction before any row locks.

        MessagingService and DeliveryService call this first in every write scope.
        The PostgreSQL adapter holds one fixed native transaction advisory lock
        until outer commit/rollback. Assign each changed Message a fresh sequence
        revision only under that lock; later revisions cannot commit past earlier
        work. Rollback gaps are valid. No external I/O, autonomous commit, global
        delivery worker lock or persistent event table is introduced.
        """
        ...

    def changes(self, project_uid: UUID, participant: Participant | None, after: int, limit: int) -> JournalPage:
        """Read latest visible upserts above after in ascending revision order.

        None selects Owner inspection; a role selects only its sent/received rows.
        The adapter reads a committed Project high-water revision, selects up to
        limit+1 matching current rows through that boundary, and advances through
        only returned rows while more remain, otherwise through the high-water.
        Updates beyond the boundary appear on a subsequent page. Never advance
        past an unreturned matching row. Empty is valid; storage failure raises
        PersistenceError. A future/invalid revision requires a fresh replay.
        Query transactions are read-only and end before notification waits.
        """
        ...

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

        This retained initial-handoff capability is exercised by repository tests;
        production delivery uses pending/save_delivery with retry eligibility.
        Exclude records with any handoff metadata; never blindly repeat uncertainty.
        """
        ...

    def record_handoff(self, attribution: DeliveryAttribution) -> None:
        """Stage metadata on the locked PENDING record before any host I/O.

        Retain all earlier correlation/Runtime/closed-assignment facts. Refuse a
        concurrent or already-progressed claim with CommunicationDeniedError.
        Successful outer commit is required before returning a DeliveryOffer.
        """
        ...

    def pending(
        self, role_uid: UUID, limit: int = 100, *, after: tuple[datetime, UUID] | None = None,
    ) -> tuple[JournalEntry, ...]:
        """Lock a role-specific PENDING batch in acceptance/UID order.

        DeliveryService evaluates native eligibility and bypasses review-required
        records. Select only this role's rows without filtering away uncertainty.
        The caller first serializes its short journal-write scope for commit-safe
        revisions; no lock spans host I/O or notification waits.
        The optional exclusive (accepted_datetime, uid) boundary lets the caller
        advance past a review-only page without stranding the next eligible row.
        This is internal keyset selection, not a public conversation cursor API.
        """
        ...

    def pending_recovery(self, limit: int = 100) -> tuple[JournalEntry, ...]:
        """Read bounded PENDING work for explicit startup/manual reconstruction.

        DeliveryService excludes unoccupied, paused and unsafe work before Redis
        I/O. A missing/trimmed hint never strands work: role polling reads pending
        even when a different poll has already consumed the global hint.
        """
        ...

    def save_delivery(self, entry: JournalEntry) -> None:
        """Stage operational metadata/diagnostics on the caller's locked Message.

        Preserve immutable Message, accepted time, positive milestones and all
        earlier Runtime/correlation/closed-assignment facts. Retrying uncertainty
        changes the last attribution's count/time, not its original correlation.
        No autonomous commit, Envelope regression or external I/O.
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
        addressed to the exact role. Bound to limit; changes supplies incremental
        catch-up separately. Include inactive Project history for the Owner.
        """
        ...


class MessageQueue(Protocol):
    """Transient Redis Stream hints consumed after MessagingService commits.

    Enqueue only UID references. Delivery takes current authority and
    responsibility from PostgreSQL; Redis loss never deletes accepted history.
    Reconstruction/consumption retains no duplicate persistent payload.
    """

    def offer(self, message_uid: UUID) -> None:
        """Add a UID hint outside SQL; raise DeliveryUnavailableError on Redis failure."""
        ...

    def take_hints(self, limit: int = 100) -> tuple[UUID, ...]:
        """Consume/ack bounded Stream UID hints outside SQL, not delivery evidence.

        Single-Node consumption may immediately remove observed entries. Duplicate,
        absent or trimmed hints never determine journal eligibility/FIFO; each
        authenticated poll reads PostgreSQL regardless. Empty means a successful
        empty read; Redis failure raises DeliveryUnavailableError.
        """
        ...

    def rebuild(self, message_uids: tuple[UUID, ...]) -> None:
        """Replace transient hints at explicit startup/recovery outside SQL.

        Use bounded eligible UID references only, not complete Messages. Do not
        loop circulating orphan/disconnected work. PostgreSQL polling recovers
        records beyond this bounded hint batch; no worker/outbox framework.
        """
        ...


class ConversationWakeups(Protocol):
    """Replaceable Redis Pub/Sub hints consumed outside SQL by conversation feeds.

    Node composition supplies the concrete adapter. A wake-up contains only the
    Project UID, never content, attribution or authoritative receipt state.
    """

    def publish(self, project_uid: UUID) -> None:
        """Publish after confirmed journal commit; failure is DeliveryUnavailableError."""
        ...

    def wait(self, project_uid: UUID, timeout_seconds: float) -> None:
        """Wait at most the supplied finite interval, then permit journal polling.

        A missed/spurious notification or successful timeout returns normally.
        Redis failure raises DeliveryUnavailableError; callers still catch up
        from PostgreSQL. Own and close the subscription within this call; never
        retain a SQL Session or unbounded event buffer while waiting.
        """
        ...


class RuntimeGateway(Protocol):
    """Supported input boundary consumed by deliver_to_host's native adapter loop.

    The manually started Codex gateway uses official local App Server stdio.
    The selected Claude SDK adapter consumes the same contract and six MCP tools.
    The selected Dot event adapter consumes the same native offers and six tools;
    its callback receipt is not host acceptance and its idempotency flag is false.
    Each owns a dedicated retained context, not Node business policy or another
    authenticated Lighthouse Session. No GUI/terminal scraping.
    """

    def accept(self, offer: DeliveryOffer) -> HostReceipt | None:
        """Accept one immutable input or return None when acceptance is uncertain.

        Establish DELIVERED only from the intended context's supported input
        evidence, never turn/start success alone. READ requires explicit active
        consumption. Recognize the Message UID deterministically from retained
        host history, including ordinary restart; never use model memory. If that
        cannot be established, retain uncertainty rather than repeat input. Raise
        DeliveryUnavailableError only for established pre-handoff unavailability.
        Same-Runtime retries preserve the original correlation and complete offer;
        an exact retained input must not initiate another reasoning turn. The
        integration declares that guarantee programmatically through TakeNext,
        not through model reasoning or its provider label.
        A fresh/different context is not evidence that an earlier context never
        accepted input. Supply the actual retained host_context_ref on each poll;
        uncertainty cannot move to a new context, even for the same Runtime.
        Claude SDK history supplies positive matches only: an absent match or
        incomplete history never authorizes another uncertain input submission.
        Every Claude reoffer (offer_count > 1) is history-only because the offer
        does not distinguish prior non-acceptance from uncertainty. A missing
        match may therefore leave genuinely unsubmitted work held for review.
        Dot sends each first offer once to its freshly verified subscription.
        It returns None for transport-only evidence and does not resend reoffers;
        explicit authenticated READ establishes consumption through MessagingService.
        Fresh subscription setup after restart must target the same approved chat.
        Node UID deduplication does not deduplicate different newly prepared replies;
        retry outgoing submission only with the exact original prepared Message.
        """
        ...

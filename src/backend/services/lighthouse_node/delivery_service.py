"""Coordinate one durable role handoff without cross-process database Sessions."""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.communication import DeliveryAttribution, DeliveryDisposition, DeliveryOffer, HandoffOutcome, JournalEntry
from src.backend.domain.message import Envelope, MessageStatus
from src.backend.domain.errors.messaging import CommunicationDeniedError, DeliveryUnavailableError
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.permissions.message import Message as MessagePermission
from src.backend.domain.project import ProjectState
from src.backend.domain.runtime_participation import ConnectionState
from src.backend.domain.role_assignment import RoleAssignment
from src.backend.services.contracts.communications import CommunicationsJournal, ConversationWakeups
from src.backend.services.contracts.project_participation import ProjectParticipationRepository
from src.backend.services.contracts.runtime_participation import NodeRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.lighthouse_node.message_authority import current_runtime
from src.backend.services.lighthouse_node.runtime_participation_service import RuntimeParticipationService
from src.backend.services.models.communications import HandoffReport


class DeliveryService:
    """Own the Node-side claim committed before an outward-poll response.

    The manually started host adapter polls only when its own context is ready;
    heartbeat runs independently. Busy/unoccupied/disconnected roles keep durable
    PENDING responsibility. Same-context retries retain original attribution.
    """

    def __init__(
        self, journal: CommunicationsJournal, roles: ProjectParticipationRepository,
        nodes: NodeRepository, transactions: TransactionManager, runtime: RuntimeParticipationService,
        *, clock: Callable[[], datetime] | None = None,
        wakeups: ConversationWakeups | None = None,
    ) -> None:
        """Inject worker-local persistence and the existing Session admission Service."""
        self._journal, self._roles, self._nodes = journal, roles, nodes
        self._transactions, self._runtime = transactions, runtime
        self._clock = clock or (lambda: datetime.now(UTC))
        self._wakeups = wakeups

    def _notify(self, project_uid: UUID) -> None:
        """Publish only a post-commit hint; replay is authoritative on Redis loss."""
        if self._wakeups is not None:
            try:
                self._wakeups.publish(project_uid)
            except DeliveryUnavailableError:
                pass

    def report_outcome(self, request: HandoffReport, *, token: str) -> Envelope:
        """Persist authenticated integration evidence without advancing milestones.

        Validate current key/Session and exact Runtime/correlation/offer count.
        A stale negative report cannot undo delivery or describe a newer offer.
        Assignment closure does not erase attribution or grant new role authority.
        """
        access = self._runtime.get_access(token)
        with self._transactions.transaction():
            self._journal.serialize_changes()
            current_runtime(self._nodes, access)
            entry = self._journal.get(request.message_uid, for_update=True)
            attempt = entry.attempts[-1] if entry is not None and entry.attempts else None
            if (attempt is None or attempt.runtime_uid != access.runtime_uid
                    or attempt.correlation_uid != request.correlation_uid):
                raise CommunicationDeniedError(error_messages.OUTCOME_HANDOFF_MISMATCH)
            if (request.outcome is HandoffOutcome.NOT_ACCEPTED
                    and attempt.disposition is not DeliveryDisposition.NEW_INPUT):
                raise CommunicationDeniedError(error_messages.OUTCOME_REFUSAL_REQUIRES_INPUT)
            if entry.envelope.status is not MessageStatus.PENDING:
                return entry.envelope
            if attempt.offer_count != request.offer_count:
                raise CommunicationDeniedError(error_messages.OUTCOME_OFFER_STALE)
            updated = attempt.reported(request.outcome, self._clock())
            self._journal.save_delivery(replace(entry, attempts=(*entry.attempts[:-1], updated),
                                                diagnostic=updated.outcome.value))
        self._notify(entry.envelope.message.project_uid)
        return entry.envelope

    def _eligible_assignment(self, entry: JournalEntry) -> RoleAssignment | None:
        """Check current persisted eligibility for an Owner retry request."""
        message = entry.envelope.message
        role = self._roles.get_role(message.recipient.project_role_uid)
        assignment = self._roles.get_role_assignment(role.uid) if role is not None else None
        configuration = self._nodes.get_configuration()
        authority = self._nodes.get_authority(assignment.runtime_uid) if assignment is not None else None
        if (entry.envelope.status is not MessageStatus.PENDING or role is None or assignment is None
                or configuration is None or configuration.desired_mode is not NodeAvailability.ENABLED
                or self._roles.get_project_state(message.project_uid) is not ProjectState.ACTIVE
                or MessagePermission.read not in role.permissions or authority is None
                or not authority.permits(configuration.node.uid)):
            return None
        if entry.attempts and not entry.attempts[-1].can_retry(
            self._clock(), assignment.runtime_uid, assignment.uid,
            idempotent_acceptance=entry.attempts[-1].idempotent_acceptance, manual=True,
            host_context_ref=entry.attempts[-1].host_context_ref,
        ):
            return None
        return assignment

    def request_retry(self, message_uid: UUID, *, owner: OwnerAuthority) -> Envelope:
        """Grant one safe Owner-requested offer; refuse unsafe/in-flight retries.

        A pending current occupant, elapsed deadline/backoff and reliable same-
        Runtime idempotency are still required for uncertainty. Permanent failures
        cannot be overridden. Preserve all Message/Envelope identity and history.
        Conversation wake-up follows commit; a missed wake-up does not undo the request.
        """
        with self._transactions.transaction():
            self._journal.serialize_changes()
            entry = self._journal.get(message_uid, for_update=True)
            if entry is None or not entry.attempts or self._eligible_assignment(entry) is None:
                raise CommunicationDeniedError(error_messages.MSG_RETRY_INELIGIBLE)
            last = replace(entry.attempts[-1], retry_requested=True)
            self._journal.save_delivery(replace(entry, attempts=(*entry.attempts[:-1], last),
                                                diagnostic="Owner requested a safe retry"))
            envelope = entry.envelope
        self._notify(envelope.message.project_uid)
        return envelope

    def take_next(
        self, *, token: str, idempotent_acceptance: bool = False, host_context_ref: str = "",
    ) -> DeliveryOffer | None:
        """Commit one safe handoff before notifying readers of its metadata."""
        offer = self._take_next(token=token, idempotent_acceptance=idempotent_acceptance,
                                host_context_ref=host_context_ref)
        if offer is not None:
            self._notify(offer.message.project_uid)
        return offer

    def _take_next(
        self, *, token: str, idempotent_acceptance: bool, host_context_ref: str,
    ) -> DeliveryOffer | None:
        """Claim FIFO eligible input for this current role, or report no work.

        Session/Redis I/O finishes before SQL. Fresh authority, Project activity,
        read permission and Node mode are checked before metadata commits. A
        dropped response is an uncertain attempt, never automatic non-delivery.
        """
        access = self._runtime.get_access(token)
        if access.connection_state is not ConnectionState.CONNECTED:
            return None
        with self._transactions.transaction():
            self._journal.serialize_changes()
            current_runtime(self._nodes, access)
            configuration = self._nodes.get_configuration()
            if configuration.desired_mode is not NodeAvailability.ENABLED:
                return None
            assignment = self._roles.get_runtime_assignment(access.runtime_uid)
            if assignment is None:
                return None
            role = self._roles.get_role(assignment.project_role_uid)
            state = self._roles.get_project_state(role.project_uid) if role is not None else None
            if state is not ProjectState.ACTIVE:
                return None
            if MessagePermission.read not in role.permissions:
                raise CommunicationDeniedError(error_messages.ROLE_READ_DENIED)
            now = self._clock()
            policy = {"idempotent_acceptance": idempotent_acceptance, "host_context_ref": host_context_ref}
            after = None
            while page := self._journal.pending(role.uid, after=after):
                for entry in page:
                    last = entry.attempts[-1] if entry.attempts else None
                    if last is not None:
                        if last.requires_review(access.runtime_uid, assignment.uid, **policy):
                            continue
                        if now < last.retry_time():
                            return None  # An ordinary head wait preserves role FIFO.
                    return self._claim(entry, assignment, now, MessagePermission.acknowledge in role.permissions,
                                       idempotent_acceptance=idempotent_acceptance, host_context_ref=host_context_ref)
                edge = page[-1].envelope
                after = (edge.accepted_datetime, edge.message.uid)
        return None

    def _claim(
        self, entry: JournalEntry, assignment: RoleAssignment, now: datetime, acknowledgement_allowed: bool,
        *, idempotent_acceptance: bool, host_context_ref: str,
    ) -> DeliveryOffer:
        """Stage a locked claim while retaining all earlier correlations and positive evidence."""
        last = entry.attempts[-1] if entry.attempts else None
        if last is not None and not last.refused_new_input:
            attempt = last.reoffered(now)
            attempts = (*entry.attempts[:-1], attempt)
        else:
            attempt = DeliveryAttribution(
                entry.envelope.message.uid, assignment.runtime_uid, assignment.uid, uuid4(), now,
                acknowledgement_allowed, idempotent_acceptance=idempotent_acceptance,
                offer_count=last.offer_count + 1 if last is not None else 1,
                host_context_ref=host_context_ref,
                disposition=DeliveryDisposition.NEW_INPUT,
            )
            attempts = (*entry.attempts, attempt)
        diagnostic = "Awaiting recipient evidence" if last is None else "Retry offered; awaiting recipient evidence"
        self._journal.save_delivery(replace(entry, attempts=attempts, diagnostic=diagnostic))
        return DeliveryOffer(entry.envelope.message, attempt.correlation_uid, attempt.offer_count, attempt.disposition)

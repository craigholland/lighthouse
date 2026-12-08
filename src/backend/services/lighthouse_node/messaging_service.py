"""Own durable role-addressed acceptance and correlated recipient evidence."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.communication import ReceiptMilestone, SubmissionAttribution
from src.backend.domain.errors.messaging import (
    CommunicationDeniedError, CommunicationNotFoundError, DeliveryUnavailableError, MessageConflictError,
)
from src.backend.domain.message import Envelope, Message, MessageStatus, Participant, ParticipantKind
from src.backend.domain.permissions.message import Message as MessagePermission
from src.backend.services.contracts.communications import CommunicationsJournal, ConversationWakeups, MessageQueue
from src.backend.services.contracts.project_participation import ProjectParticipationRepository
from src.backend.services.contracts.runtime_participation import NodeRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.lighthouse_node.message_authority import current_role, current_runtime, project_scope
from src.backend.services.lighthouse_node.runtime_participation_service import RuntimeParticipationService
from src.backend.services.models.communications import MessageDraft, ReceiptInput
from src.backend.services.models.runtime_participation import RuntimeAccessView


class MessagingService:
    """Share one acceptance/evidence policy across gRPC and official MCP adapters.

    Supply exactly one trusted OwnerAuthority or integration-only Runtime token.
    Transport adapters authenticate Owner/service metadata; request data cannot
    construct authority. Runtime lookup/Redis ends before journal SQL scopes.
    Queue hints occur after confirmed commit and cannot retract acceptance.
    """

    def __init__(
        self, journal: CommunicationsJournal, roles: ProjectParticipationRepository,
        nodes: NodeRepository, transactions: TransactionManager, runtime: RuntimeParticipationService,
        queue: MessageQueue, *, clock: Callable[[], datetime] | None = None,
        wakeups: ConversationWakeups | None = None,
    ) -> None:
        """Inject this worker's journal/authority ports and independent external queue."""
        self._journal, self._roles, self._nodes = journal, roles, nodes
        self._transactions, self._runtime, self._queue = transactions, runtime, queue
        self._clock = clock or (lambda: datetime.now(UTC))
        self._wakeups = wakeups

    def _notify(self, project_uid: UUID) -> None:
        """Wake readers after confirmed commit; a lost hint never loses history."""
        if self._wakeups is not None:
            try:
                self._wakeups.publish(project_uid)
            except DeliveryUnavailableError:
                pass  # Periodic PostgreSQL replay recovers even a missed publish.

    def _access(self, owner: OwnerAuthority | None, token: str | None) -> RuntimeAccessView | None:
        """Resolve one authority source before opening any communication transaction."""
        if (owner is None) == (token is None):
            raise CommunicationDeniedError(error_messages.AUTHORITY_SOURCE_REQUIRED)
        return self._runtime.get_access(token) if token is not None else None

    def _sender(
        self, project_uid: UUID, access: RuntimeAccessView | None, *, active: bool,
    ) -> tuple[Participant, SubmissionAttribution | None]:
        """Derive sender and internal history from current authority within SQL."""
        if access is None:
            project_scope(self._roles, project_uid, active=active)
            return Participant(ParticipantKind.OWNER), None
        role, assignment = current_role(
            self._roles, self._nodes, access, project_uid, MessagePermission.send, active=active,
        )
        return Participant(ParticipantKind.PROJECT_ROLE, role.uid), SubmissionAttribution(access.runtime_uid, assignment.uid)

    def _destination(self, project_uid: UUID, recipient: Participant) -> None:
        """Allow an unoccupied role, while rejecting a role from another Project."""
        if recipient.kind is ParticipantKind.PROJECT_ROLE:
            role = self._roles.get_role(recipient.project_role_uid)
            if role is None or role.project_uid != project_uid:
                raise CommunicationNotFoundError(error_messages.RECIPIENT_PROJECT_MISMATCH)

    def _reply(self, message: Message) -> None:
        """Keep reply correlation in Project scope and within the sender's visibility."""
        if message.reply_to_uid is None:
            return
        prior = self._journal.get(message.reply_to_uid)
        if (prior is None or prior.envelope.message.project_uid != message.project_uid
                or (message.sender.kind is ParticipantKind.PROJECT_ROLE
                    and message.sender not in (prior.envelope.message.sender, prior.envelope.message.recipient))):
            raise CommunicationNotFoundError(error_messages.REPLY_NOT_VISIBLE)

    def prepare_message(
        self, request: MessageDraft, *, owner: OwnerAuthority | None = None, token: str | None = None,
    ) -> Message:
        """Allocate UUID/time without persistence; caller retains the complete value.

        Submission rechecks authority. An unknown submission outcome must retry
        this same value, never silently call preparation to invent another UID.
        This candidate is neither a reservation nor a required provenance proof;
        directly constructed valid Messages may use the same submission boundary.
        """
        access = self._access(owner, token)
        with self._transactions.transaction(read_only=True):
            sender, _ = self._sender(request.project_uid, access, active=True)
            self._destination(request.project_uid, request.recipient)
            message = Message(uuid4(), request.project_uid, sender, request.recipient,
                              request.content, self._clock(), request.reply_to_uid)
            self._reply(message)
        return message

    def submit_message(
        self, message: Message, *, owner: OwnerAuthority | None = None, token: str | None = None,
    ) -> Envelope:
        """Return only after acceptance commit; exact UID retry returns existing state.

        Conflicting reuse raises MessageConflictError. Current sender authority is
        required even for a retry; a former occupant cannot impersonate its role.
        An identical already-accepted retry may return history while inactive.
        PersistenceError, including unknown commit, propagates without queue work.
        Prior preparation is not required. Caller creation time is retained;
        Node acceptance time governs journal order. Different UIDs represent
        distinct sends even when their text is identical.
        """
        MessageDraft(project_uid=message.project_uid, recipient=message.recipient,
                     content=message.content, reply_to_uid=message.reply_to_uid)
        access = self._access(owner, token)
        queued = False
        with self._transactions.transaction():
            self._journal.serialize_changes()
            sender, attribution = self._sender(message.project_uid, access, active=False)
            if message.sender != sender:
                raise CommunicationDeniedError(error_messages.MSG_SENDER_MISMATCH)
            existing = self._journal.get(message.uid)
            if existing is not None:
                if existing.envelope.message != message:
                    raise MessageConflictError(error_messages.MSG_UID_CONTENT_CONFLICT)
                return existing.envelope
            project_scope(self._roles, message.project_uid)
            self._destination(message.project_uid, message.recipient)
            self._reply(message)
            envelope = Envelope(message, MessageStatus.PENDING, self._clock())
            if message.recipient.kind is ParticipantKind.OWNER:
                envelope.mark_delivered(envelope.accepted_datetime)
            result = self._journal.accept(envelope, attribution)
            queued = (result.status is MessageStatus.PENDING
                      and self._roles.get_role_assignment(message.recipient.project_role_uid) is not None)
        if queued:
            try:
                self._queue.offer(message.uid)
            except DeliveryUnavailableError:
                pass  # PostgreSQL retains responsibility; acceptance remains confirmed.
        self._notify(message.project_uid)
        return result

    def acknowledge(self, request: ReceiptInput, *, token: str) -> Envelope:
        """Accept current-key evidence for this Runtime's recorded historical attempt.

        Correlation, Runtime and the attempt's acknowledgement permission must
        match. Assignment closure/inactive Project does not erase that fact; it
        grants no new role authority. Revoked/unverifiable keys cannot enter this
        path. Use observed Node time, never a client-claimed timestamp.
        After reconnect use the new current Session with the original Message UID
        and recorded correlation; acknowledgement never creates another handoff.
        """
        return self._record_receipt(request, token=token, host_confirmation=False)

    def confirm_delivery(self, message_uid: UUID, correlation_uid: UUID, *, token: str) -> Envelope:
        """Record host acceptance for the exact prior attempt, never Agent READ."""
        return self._record_receipt(
            ReceiptInput(message_uid=message_uid, correlation_uid=correlation_uid, milestone=ReceiptMilestone.DELIVERED),
            token=token, host_confirmation=True,
        )

    def _record_receipt(self, request: ReceiptInput, *, token: str, host_confirmation: bool) -> Envelope:
        """Share current authority, historical matching and monotonic journal writes."""
        access = self._runtime.get_access(token)
        with self._transactions.transaction():
            self._journal.serialize_changes()
            current_runtime(self._nodes, access)
            entry = self._journal.get(request.message_uid, for_update=True)
            attempt = next((a for a in entry.attempts
                            if a.message_uid == request.message_uid and a.correlation_uid == request.correlation_uid
                            and a.runtime_uid == access.runtime_uid),
                           None) if entry is not None else None
            if attempt is None or (not host_confirmation and not attempt.acknowledgement_allowed):
                raise CommunicationDeniedError(error_messages.RECEIPT_ATTEMPT_MISMATCH)
            envelope = entry.envelope
            if request.milestone is ReceiptMilestone.READ:
                envelope.mark_read(self._clock())
            else:
                envelope.mark_delivered(self._clock())
            self._journal.save_envelope(envelope)
        self._notify(envelope.message.project_uid)
        return envelope

    def owner_read(self, message_uid: UUID, *, owner: OwnerAuthority) -> Envelope:
        """Record explicit Owner viewing of an Owner-addressed retained Message."""
        with self._transactions.transaction():
            self._journal.serialize_changes()
            entry = self._journal.get(message_uid, for_update=True)
            if entry is None or entry.envelope.message.recipient.kind is not ParticipantKind.OWNER:
                raise CommunicationNotFoundError(error_messages.OWNER_INBOX_MSG_NOT_FOUND)
            entry.envelope.mark_read(self._clock())
            self._journal.save_envelope(entry.envelope)
        self._notify(entry.envelope.message.project_uid)
        return entry.envelope

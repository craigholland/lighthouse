"""Own bounded Owner history and current-role-safe conversation visibility."""

from hashlib import sha256
from time import sleep
from uuid import UUID

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.communication import JournalEntry
from src.backend.domain.errors.messaging import (
    CommunicationNotFoundError, ConversationResetRequiredError, DeliveryUnavailableError,
)
from src.backend.domain.message import Envelope, Participant, ParticipantKind
from src.backend.domain.permissions.message import Message as MessagePermission
from src.backend.services.contracts.communications import CommunicationsJournal, ConversationWakeups
from src.backend.services.contracts.project_participation import ProjectParticipationRepository
from src.backend.services.contracts.runtime_participation import NodeRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.lighthouse_node.message_authority import current_role, project_scope
from src.backend.services.lighthouse_node.runtime_participation_service import RuntimeParticipationService
from src.backend.services.models.communications import (
    MAX_HISTORY_MESSAGES, ConversationView, OwnerConversationChanges,
    RuntimeConversationChanges, RuntimeProjectView,
)


def _cursor_scope(project_uid: UUID, assignment_uid: UUID | None = None) -> str:
    """Fingerprint the authorized query view without exposing assignment identity."""
    return sha256(f"{project_uid}:{assignment_uid or 'owner'}".encode("ascii")).hexdigest()


def _revision(cursor: str, scope: str) -> int:
    """Read a bounded query cursor; changed view requires replay, never authority."""
    if not cursor:
        return 0
    if len(cursor) > 100:
        raise ValueError(error_messages.INVALID_CONVERSATION_CURSOR)
    parts = cursor.split(".")
    if len(parts) != 3 or parts[0] != "1" or not parts[2].isascii() or not parts[2].isdecimal():
        raise ValueError(error_messages.INVALID_CONVERSATION_CURSOR)
    if parts[1] != scope:
        raise ConversationResetRequiredError(error_messages.CONVERSATION_VIEW_CHANGED_REPLAY_FROM_AN_EMPTY_CURSOR)
    value = int(parts[2])
    if value > 2**63 - 1:
        raise ValueError(error_messages.INVALID_CONVERSATION_REVISION)
    return value


class ConversationService:
    """Expose committed history, preserving Owner inspection and role privacy.

    Backend proxies Owner calls through the authenticated service boundary. Runtime
    calls resolve the current Session/role; ordinary values never expose internal
    Runtime/assignment attribution. Changes replay latest retained rows; no separate
    event log, persistent Receipt or observer authority cache is introduced.
    """

    def __init__(
        self, journal: CommunicationsJournal, roles: ProjectParticipationRepository,
        nodes: NodeRepository, transactions: TransactionManager, runtime: RuntimeParticipationService,
        *, wakeups: ConversationWakeups | None = None,
    ) -> None:
        """Inject this worker's shared journal/authority Session and transaction port."""
        self._journal, self._roles, self._nodes = journal, roles, nodes
        self._transactions, self._runtime = transactions, runtime
        self._wakeups = wakeups

    def owner_changes(
        self, project_uid: UUID, *, owner: OwnerAuthority, cursor: str = "", limit: int = 50,
    ) -> OwnerConversationChanges:
        """Read authoritative Owner upserts, including inactive Project history.

        Empty cursor replays all retained rows through bounded pages. Retain and
        advance the cursor only after applying the page by Message UID. Missing
        Projects raise CommunicationNotFoundError, not an empty successful feed.
        """
        if not 1 <= limit <= MAX_HISTORY_MESSAGES:
            raise ValueError(error_messages.CHANGE_LIMIT_MUST_BE_BETWEEN_1_AND_100)
        scope = _cursor_scope(project_uid)
        with self._transactions.transaction(read_only=True):
            project_scope(self._roles, project_uid, active=False)
            page = self._journal.changes(project_uid, None, _revision(cursor, scope), limit)
            return OwnerConversationChanges(project_uid=project_uid, entries=tuple(c.entry for c in page.changes),
                                            next_cursor=f"1.{scope}.{page.next_revision}", has_more=page.has_more)

    def runtime_changes(
        self, project_uid: UUID, *, token: str, cursor: str = "", limit: int = 50,
    ) -> RuntimeConversationChanges:
        """Revalidate current authority for each role-safe page, never inferring READ.

        A changed Project/assignment view rejects the old cursor with
        ConversationResetRequiredError. Replay from empty so older newly visible
        records cannot be hidden below another view's revision. Sessions can
        reconnect within the same retained assignment without inventing identity.
        """
        if not 1 <= limit <= MAX_HISTORY_MESSAGES:
            raise ValueError(error_messages.CHANGE_LIMIT_MUST_BE_BETWEEN_1_AND_100)
        access = self._runtime.get_access(token)
        with self._transactions.transaction(read_only=True):
            role, assignment = current_role(self._roles, self._nodes, access, project_uid,
                                            MessagePermission.read, active=False)
            scope = _cursor_scope(project_uid, assignment.uid)
            participant = Participant(ParticipantKind.PROJECT_ROLE, role.uid)
            page = self._journal.changes(project_uid, participant, _revision(cursor, scope), limit)
            return RuntimeConversationChanges(project_uid=project_uid, messages=tuple(c.entry.envelope for c in page.changes),
                                              next_cursor=f"1.{scope}.{page.next_revision}", has_more=page.has_more)

    def wait_for_changes(self, project_uid: UUID, *, timeout_seconds: float = 5) -> None:
        """Wait outside SQL between authorized pages; always poll again afterward.

        Streaming adapters call a fresh authorized page before each wait and
        revalidate after it. Bound a stream to 60 seconds/client deadline and one
        page in flight; reconnect using only its last applied cursor. Do not spawn
        Agent turns for routine receipts. A wake-up is never access or READ proof.
        """
        if not 0 < timeout_seconds <= 5:
            raise ValueError(error_messages.CONVERSATION_WAIT_MUST_BE_GREATER_THAN_ZERO_AND_AT_MOST_FIVE_SECONDS)
        if self._wakeups is None:
            raise DeliveryUnavailableError(error_messages.CONVERSATION_WAKE_UPS_ARE_NOT_CONFIGURED)
        try:
            self._wakeups.wait(project_uid, timeout_seconds)
        except DeliveryUnavailableError:
            sleep(timeout_seconds)  # Keep failed Pub/Sub from causing a tight query loop.

    def owner_history(self, project_uid: UUID, *, owner: OwnerAuthority, limit: int = 50) -> tuple[JournalEntry, ...]:
        """Read retained Project history/attribution even while inactive or Node-suspended."""
        if not 1 <= limit <= MAX_HISTORY_MESSAGES:
            raise ValueError(error_messages.HISTORY_LIMIT_MUST_BE_BETWEEN_1_AND_100)
        with self._transactions.transaction(read_only=True):
            project_scope(self._roles, project_uid, active=False)
            return self._journal.conversation(project_uid, None, limit)

    def runtime_history(self, project_uid: UUID, *, token: str, limit: int = 50) -> ConversationView:
        """Read only the current role's sent/received Messages, without attribution."""
        if not 1 <= limit <= MAX_HISTORY_MESSAGES:
            raise ValueError(error_messages.HISTORY_LIMIT_MUST_BE_BETWEEN_1_AND_100)
        access = self._runtime.get_access(token)
        with self._transactions.transaction(read_only=True):
            role, _ = current_role(self._roles, self._nodes, access, project_uid, MessagePermission.read, active=False)
            participant = Participant(ParticipantKind.PROJECT_ROLE, role.uid)
            entries = self._journal.conversation(project_uid, participant, limit)
            return ConversationView(project_uid=project_uid, messages=tuple(e.envelope for e in entries))

    def project_context(self, project_uid: UUID, *, token: str) -> RuntimeProjectView:
        """List participating role definitions and the caller's own role, without occupants."""
        access = self._runtime.get_access(token)
        with self._transactions.transaction(read_only=True):
            role, _ = current_role(self._roles, self._nodes, access, project_uid, MessagePermission.read, active=False)
            return RuntimeProjectView(project_uid=project_uid, own_role_uid=role.uid,
                                      roles=self._roles.list_roles(project_uid))

    def sent_status(self, message_uid: UUID, *, token: str) -> Envelope:
        """Read this current role's sent Message status; no former-Runtime privilege."""
        access = self._runtime.get_access(token)
        with self._transactions.transaction(read_only=True):
            entry = self._journal.get(message_uid)
            if entry is None:
                raise CommunicationNotFoundError(error_messages.SENT_MESSAGE_DOES_NOT_EXIST)
            role, _ = current_role(self._roles, self._nodes, access, entry.envelope.message.project_uid,
                                   MessagePermission.read, active=False)
            if entry.envelope.message.sender != Participant(ParticipantKind.PROJECT_ROLE, role.uid):
                raise CommunicationNotFoundError(error_messages.SENT_MESSAGE_IS_NOT_VISIBLE_TO_THIS_ROLE)
            return entry.envelope

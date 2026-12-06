"""Own bounded Owner history and current-role-safe conversation visibility."""

from uuid import UUID

from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.communication import JournalEntry
from src.backend.domain.errors.messaging import CommunicationNotFoundError
from src.backend.domain.message import Envelope, Participant, ParticipantKind
from src.backend.domain.permissions.message import Message as MessagePermission
from src.backend.services.contracts.communications import CommunicationsJournal
from src.backend.services.contracts.project_participation import ProjectParticipationRepository
from src.backend.services.contracts.runtime_participation import NodeRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.lighthouse_node.message_authority import current_role, project_scope
from src.backend.services.lighthouse_node.runtime_participation_service import RuntimeParticipationService
from src.backend.services.models.communications import MAX_HISTORY_MESSAGES, ConversationView, RuntimeProjectView


class ConversationService:
    """Expose committed history, preserving Owner inspection and role privacy.

    Backend proxies Owner calls through the authenticated service boundary. Runtime
    calls resolve the current Session/role; ordinary values never expose internal
    Runtime/assignment attribution. Bounded snapshots are not MVP-07 streaming.
    """

    def __init__(
        self, journal: CommunicationsJournal, roles: ProjectParticipationRepository,
        nodes: NodeRepository, transactions: TransactionManager, runtime: RuntimeParticipationService,
    ) -> None:
        """Inject this worker's shared journal/authority Session and transaction port."""
        self._journal, self._roles, self._nodes = journal, roles, nodes
        self._transactions, self._runtime = transactions, runtime

    def owner_history(self, project_uid: UUID, *, owner: OwnerAuthority, limit: int = 50) -> tuple[JournalEntry, ...]:
        """Read retained Project history/attribution even while inactive or Node-suspended."""
        if not 1 <= limit <= MAX_HISTORY_MESSAGES:
            raise ValueError("History limit must be between 1 and 100")
        with self._transactions.transaction(read_only=True):
            project_scope(self._roles, project_uid, active=False)
            return self._journal.conversation(project_uid, None, limit)

    def runtime_history(self, project_uid: UUID, *, token: str, limit: int = 50) -> ConversationView:
        """Read only the current role's sent/received Messages, without attribution."""
        if not 1 <= limit <= MAX_HISTORY_MESSAGES:
            raise ValueError("History limit must be between 1 and 100")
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
                raise CommunicationNotFoundError("Sent Message does not exist")
            role, _ = current_role(self._roles, self._nodes, access, entry.envelope.message.project_uid,
                                   MessagePermission.read, active=False)
            if entry.envelope.message.sender != Participant(ParticipantKind.PROJECT_ROLE, role.uid):
                raise CommunicationNotFoundError("Sent Message is not visible to this role")
            return entry.envelope

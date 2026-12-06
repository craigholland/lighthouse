"""Coordinate one durable role handoff without cross-process database Sessions."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from src.backend.domain.communication import DeliveryAttribution, DeliveryOffer, HostReceipt
from src.backend.domain.errors.messaging import CommunicationDeniedError, MessageInvariantError
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.permissions.message import Message as MessagePermission
from src.backend.domain.project import ProjectState
from src.backend.domain.runtime_participation import ConnectionState
from src.backend.services.contracts.communications import CommunicationsJournal, RuntimeGateway
from src.backend.services.contracts.project_participation import ProjectParticipationRepository
from src.backend.services.contracts.runtime_participation import NodeRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.lighthouse_node.message_authority import current_runtime
from src.backend.services.lighthouse_node.runtime_participation_service import RuntimeParticipationService


def deliver_to_host(offer: DeliveryOffer, gateway: RuntimeGateway) -> HostReceipt | None:
    """Run the native adapter's host boundary and reject mismatched evidence.

    This small delivery operation runs on the host with no database dependency.
    The adapter polls take_next, calls this with its Codex gateway, then submits
    any receipt through MessagingService's authenticated wire boundary. None
    preserves uncertainty. Do not infer READ from a generated reply.
    """
    receipt = gateway.accept(offer)
    if receipt is not None and (receipt.message_uid != offer.message.uid
                                or receipt.correlation_uid != offer.correlation_uid):
        raise MessageInvariantError("Host evidence does not correlate to this offered Message")
    return receipt


class DeliveryService:
    """Own the Node-side claim committed before an outward-poll response.

    The manually started host adapter polls only when its own context is ready;
    heartbeat runs independently. Busy/unoccupied/disconnected roles keep durable
    PENDING responsibility. This first increment does not repeat attempted input;
    MVP-05 adds bounded retry/recovery using actual gateway evidence.
    """

    def __init__(
        self, journal: CommunicationsJournal, roles: ProjectParticipationRepository,
        nodes: NodeRepository, transactions: TransactionManager, runtime: RuntimeParticipationService,
        *, clock: Callable[[], datetime] | None = None,
    ) -> None:
        """Inject worker-local persistence and the existing Session admission Service."""
        self._journal, self._roles, self._nodes = journal, roles, nodes
        self._transactions, self._runtime = transactions, runtime
        self._clock = clock or (lambda: datetime.now(UTC))

    def take_next(self, *, token: str) -> DeliveryOffer | None:
        """Claim FIFO unattempted input for this current role, or report no work.

        Session/Redis I/O finishes before SQL. Fresh authority, Project activity,
        read permission and Node mode are checked before metadata commits. A
        dropped response is an uncertain attempt, never automatic non-delivery.
        """
        access = self._runtime.get_access(token)
        if access.connection_state is not ConnectionState.CONNECTED:
            return None
        with self._transactions.transaction():
            current_runtime(self._nodes, access)
            configuration = self._nodes.get_configuration()
            if configuration.desired_mode is not NodeAvailability.ENABLED:
                return None
            assignment = self._roles.get_runtime_assignment(access.runtime_uid)
            if assignment is None:
                return None
            role = self._roles.get_role(assignment.project_role_uid)
            project = self._roles.get_project(role.project_uid) if role is not None else None
            if project is None or project.state is not ProjectState.ACTIVE:
                return None
            if MessagePermission.read not in role.permissions:
                raise CommunicationDeniedError("ProjectRole does not permit reading Messages")
            entry = self._journal.next_unattempted(role.uid)
            if entry is None:
                return None
            attempt = DeliveryAttribution(
                entry.envelope.message.uid, access.runtime_uid, assignment.uid, uuid4(),
                self._clock(), MessagePermission.acknowledge in role.permissions,
            )
            self._journal.record_handoff(attempt)
            offer = DeliveryOffer(entry.envelope.message, attempt.correlation_uid)
        return offer

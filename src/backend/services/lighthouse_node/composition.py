"""Wire one independent Node process without sharing database Sessions."""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from uuid import UUID

from redis import Redis

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import DeliveryUnavailableError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import NodeUnavailableError
from src.backend.services.contracts.communications import ConversationWakeups
from src.backend.infrastructure.adapters.redis_conversation_wakeups import RedisConversationWakeups
from src.backend.infrastructure.adapters.redis_message_hints import RedisMessageHints
from src.backend.infrastructure.adapters.redis_presence import RedisRuntimePresence
from src.backend.infrastructure.adapters.runtime_signatures import Ed25519RuntimeSignatureVerifier
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.lighthouse_node.availability_service import NodeAvailabilityService
from src.backend.services.lighthouse_node.conversation_service import ConversationService
from src.backend.services.lighthouse_node.delivery_service import DeliveryService
from src.backend.services.lighthouse_node.messaging_service import MessagingService
from src.backend.services.lighthouse_node.process_state import NodeProcessState
from src.backend.services.lighthouse_node.runtime_participation_service import RuntimeParticipationService
from src.backend.services.models.node_status import NodeStatus


@dataclass(frozen=True, slots=True)
class CommunicationsServices:
    """Worker-owned Services sharing only the current workflow's SQL scope."""

    messaging: MessagingService
    delivery: DeliveryService
    conversation: ConversationService


@dataclass(frozen=True, slots=True)
class NodeWorkers:
    """Create fresh Service graphs on whichever worker actually handles a call."""

    database: Database
    presence: RedisRuntimePresence
    node_uid: UUID
    queue: RedisMessageHints
    process: NodeProcessState = field(default_factory=NodeProcessState)
    wakeups: ConversationWakeups | None = None

    @classmethod
    def discover(cls, database: Database, client: Redis) -> "NodeWorkers":
        """Find persisted local identity before constructing its Redis namespace."""
        with database.open() as scope, scope.transactions.transaction(read_only=True):
            configured = scope.node.get_configuration()
        if configured is None:
            raise NodeUnavailableError(error_messages.LOCAL_NODE_START_UNINITIALIZED)
        uid = configured.node.uid
        return cls(database, RedisRuntimePresence(client, uid), uid, RedisMessageHints(client, uid),
                   wakeups=RedisConversationWakeups(client, uid))

    @contextmanager
    def _scope(self):
        """Invalidate admission if PostgreSQL preflight or a scope fails."""
        try:
            with self.database.open() as scope:
                yield scope
        except PersistenceError as error:
            if error.requires_reconciliation:
                with self.process.lock:
                    self.process.reconciliation_required = True
            raise

    def availability_call(self, operation: Callable):
        """Execute a readiness/proof call with worker-local persistence."""
        with self._scope() as scope:
            return operation(NodeAvailabilityService(scope.node, scope.transactions, self.presence, self.process,
                                                     audit=scope.audit))

    def _runtime(self, scope) -> RuntimeParticipationService:
        """Build Runtime authorization on this worker's transaction port."""
        available = NodeAvailabilityService(scope.node, scope.transactions, self.presence, self.process)
        return RuntimeParticipationService(
            self.node_uid, scope.node, scope.transactions, self.presence,
            Ed25519RuntimeSignatureVerifier(), available,
            authentication_guard=self.process.authentication_lock,
        )

    def runtime_call(self, operation: Callable):
        """Execute one Runtime operation without a process-global Session."""
        with self._scope() as scope:
            return operation(self._runtime(scope))

    def communications_call(self, operation: Callable):
        """Compose the same Services for each gRPC or MCP communication call."""
        with self._scope() as scope:
            dependencies = (scope.communications, scope.participation, scope.node, scope.transactions, self._runtime(scope))
            return operation(CommunicationsServices(
                MessagingService(*dependencies, self.queue, wakeups=self.wakeups),
                DeliveryService(*dependencies, queue=self.queue, wakeups=self.wakeups),
                ConversationService(*dependencies, wakeups=self.wakeups),
            ))

    def status(self) -> NodeStatus:
        """Report PostgreSQL preflight failure honestly without touching Redis."""
        try:
            return self.availability_call(lambda service: service.get_status())
        except PersistenceError:
            return NodeStatus(
                node=None, desired_mode=None, ready=False, postgres_ready=False, redis_ready=False,
                interfaces_ready=self.process.interfaces_ready, detail="PostgreSQL authority is unavailable",
            )

    def reconcile_startup(self) -> None:
        """Clear stale Node presence once, preserving authoritative stored mode."""
        status = self.availability_call(lambda service: service.reconcile())
        if not (status.postgres_ready and status.redis_ready and status.node is not None
                and status.node.uid == self.node_uid and not self.process.reconciliation_required):
            raise NodeUnavailableError(error_messages.NODE_RECONCILE_UNCONFIRMED)
        try:
            self.communications_call(lambda graph: graph.delivery.recover())
        except DeliveryUnavailableError:
            pass  # PostgreSQL polling remains authoritative if hints cannot be rebuilt.

    def set_interfaces_ready(self, ready: bool) -> None:
        """Set interface readiness only under the process flag guard."""
        with self.process.lock:
            self.process.interfaces_ready = ready

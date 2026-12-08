"""Coordinate persisted Node intent with actual dependency/readiness evidence."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.administration import AdministrativeAudit, OwnerAuthority
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import NodeUnavailableError, RegistryConflictError
from src.backend.domain.node_status import NodeAvailability
from src.backend.services.contracts.administrative_audit import AdministrativeAuditRepository
from src.backend.services.contracts.runtime_participation import NodeRepository, RuntimePresence
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.lighthouse_node.process_state import NodeProcessState
from src.backend.services.models.node_status import NodeStatus
from src.backend.services.models.runtime_participation import RuntimePossessionView


class NodeAvailabilityService:
    """Own minimum readiness and current proof reads, without Docker supervision.

    Each worker receives its own repositories/transaction capability plus one
    process-shared readiness state. Redis calls occur outside SQL scopes. Desired
    ENABLED/SUSPENDED is read from PostgreSQL, never guessed after a failure.
    """

    def __init__(
        self, repository: NodeRepository, transactions: TransactionManager,
        presence: RuntimePresence, process: NodeProcessState,
        *, audit: AdministrativeAuditRepository | None = None, clock: Callable[[], datetime] | None = None,
    ) -> None:
        """Retain explicit worker-local ports and separately composed process flags."""
        self._repository, self._transactions = repository, transactions
        self._presence, self._process = presence, process
        self._audit, self._clock = audit, clock or (lambda: datetime.now(UTC))

    def set_mode(self, mode: NodeAvailability, *, owner: OwnerAuthority) -> NodeStatus:
        """Commit Owner intent/audit without resetting Sessions or reconciling.

        The existing authentication guard drains earlier proof publication and
        prevents new admission across suspension. Ordinary Sessions/heartbeats
        remain valid; readiness is checked independently after the write. Repeated
        desired mode writes no duplicate audit. Missing configuration is unavailable;
        PersistenceError, including unknown commit, propagates for inspection.
        """
        if self._audit is None:
            raise RegistryConflictError(error_messages.NODE_MODE_AUDIT_MISSING)
        with self._process.authentication_lock:
            with self._transactions.transaction():
                configuration = self._repository.get_configuration(for_update=True)
                if configuration is None:
                    raise NodeUnavailableError(error_messages.LOCAL_NODE_INIT_REQUIRED)
                if configuration.desired_mode is not mode:
                    self._repository.save_mode(configuration.node.uid, mode)
                    self._audit.append(AdministrativeAudit(uuid4(), "node.suspend" if mode is NodeAvailability.SUSPENDED
                                                          else "node.enable", owner.actor,
                                                          configuration.node.uid, self._clock()))
        return self.get_status()

    def invalidate(self) -> None:
        """Close readiness until stale transient state has been reconciled."""
        with self._process.lock:
            self._process.reconciliation_required = True

    def get_status(self) -> NodeStatus:
        """Probe readiness without clearing Sessions or changing persisted intent."""
        return self._check(reconcile=False)

    def reconcile(self) -> NodeStatus:
        """Clear stale transient participation at explicit startup/recovery only."""
        return self._check(reconcile=True)

    def _check(self, *, reconcile: bool) -> NodeStatus:
        """Read authoritative identity/mode and optionally perform explicit recovery.

        A healthy suspended Node is ready for its permitted control/Session work;
        new authentication still checks ENABLED independently. PostgreSQL failure
        returns diagnostics with unknown identity/mode and performs no Redis I/O.
        """
        with self._process.lock:
            try:
                with self._transactions.transaction(read_only=True):
                    configuration = self._repository.get_configuration()
            except PersistenceError as error:
                if error.requires_reconciliation:
                    self._process.reconciliation_required = True
                return NodeStatus(node=None, desired_mode=None, ready=False, postgres_ready=False,
                                  redis_ready=False, interfaces_ready=self._process.interfaces_ready,
                                  detail="PostgreSQL authority is unavailable")
            if configuration is None:
                self._process.reconciliation_required = True
                return NodeStatus(node=None, desired_mode=None, ready=False, postgres_ready=True,
                                  redis_ready=False, interfaces_ready=self._process.interfaces_ready,
                                  detail="local Machine/Node initialization is required")
            try:
                self._presence.check_ready()
                if self._process.reconciliation_required:
                    if not reconcile:
                        return NodeStatus(node=configuration.node, desired_mode=configuration.desired_mode,
                                          ready=False, postgres_ready=True, redis_ready=True,
                                          interfaces_ready=self._process.interfaces_ready,
                                          detail="startup/recovery reconciliation is required")
                    self._presence.reset()
                with self._transactions.transaction(read_only=True):
                    current = self._repository.get_configuration()
                if current is None or current.node != configuration.node:
                    raise NodeUnavailableError(error_messages.LOCAL_NODE_ID_CHANGED)
            except (NodeUnavailableError, PersistenceError) as error:
                pg_ready = not isinstance(error, PersistenceError)
                if pg_ready or error.requires_reconciliation:
                    self._process.reconciliation_required = True
                return NodeStatus(node=configuration.node if pg_ready else None,
                                  desired_mode=configuration.desired_mode if pg_ready else None,
                                  ready=False, postgres_ready=pg_ready,
                                  redis_ready=False, interfaces_ready=self._process.interfaces_ready,
                                  detail="dependency reconciliation is incomplete")
            self._process.reconciliation_required = False
            return NodeStatus(node=current.node, desired_mode=current.desired_mode,
                              ready=self._process.interfaces_ready, postgres_ready=True, redis_ready=True,
                              interfaces_ready=self._process.interfaces_ready,
                              detail="dependencies verified" if self._process.interfaces_ready else "listeners are not ready")

    def get_possession(self, runtime_uid: UUID, credential_uid: UUID) -> RuntimePossessionView | None:
        """Read current persistent proof for Backend, without requiring Redis health."""
        try:
            with self._transactions.transaction(read_only=True):
                evidence = self._repository.get_possession(runtime_uid, credential_uid)
        except PersistenceError as error:
            if error.requires_reconciliation:
                self.invalidate()
            raise NodeUnavailableError(error_messages.PG_PROOF_UNAVAILABLE) from None
        return None if evidence is None else RuntimePossessionView.model_validate(evidence)

"""Make an exact Owner integration change in the existing Registry transaction."""

from uuid import UUID, uuid4

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_presence import RuntimeIntegrationConflictError
from src.backend.domain.registry_lifecycle import RegistryStatus, RuntimeStatus
from src.backend.domain.runtime_integration import RuntimeIntegrationBinding
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_integration import RuntimeIntegrationStore
from src.backend.services.contracts.runtime_session_store import RuntimeSessionStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.runtime_integration import BindRuntimeIntegration, RuntimeIntegrationView
from src.backend.services.owner_write_fence import OwnerWriteFence


class RuntimeIntegrations:
    """Bind a Runtime to an exact public context; never contact its provider."""

    def __init__(
        self, store: RuntimeIntegrationStore, registry: RegistryRepository,
        sessions: RuntimeSessionStore, transactions: TransactionManager,
    ) -> None:
        """Receive repositories that share the existing worker-owned transaction."""
        self._store = store
        self._registry = registry
        self._sessions = sessions
        self._transactions = transactions

    def bind(
        self, runtime_uid: UUID, command: BindRuntimeIntegration, fence: OwnerWriteFence,
    ) -> RuntimeIntegrationView:
        """Commit the binding revision, exact authority invalidation, and Owner receipt atomically.

        Args:
            runtime_uid: Exact Registry Runtime identified by the admitted Owner action.
            command: The seen binding and one new public selection.
            fence: The already claimed fresh exact-body Owner operation.

        Raises:
            RuntimeIntegrationConflictError: The target, prior binding or selection conflicts.
            PersistenceError: Storage could not confirm the operation.
        """
        request = BindRuntimeIntegration.model_validate(command)
        try:
            control = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(control)
                self._registry.serialize()
                runtime = self._registry.runtime(runtime_uid, lock=True)
                if runtime is None or runtime.status is RuntimeStatus.RETIRED:
                    raise RuntimeIntegrationConflictError()
                agent = self._registry.agent(runtime.agent_uid, lock=True)
                if agent is None or agent.status is RegistryStatus.RETIRED:
                    raise RuntimeIntegrationConflictError()
                previous = self._store.current(runtime_uid, lock=True)
                previous_uid = None if previous is None else previous.uid
                if previous_uid != request.expected_integration_uid:
                    raise RuntimeIntegrationConflictError()
                fence.require_final(control)
                now = self._registry.now()
                if previous is not None and not self._store.close(previous.uid, now):
                    raise RuntimeIntegrationConflictError()
                self._sessions.invalidate_integration(runtime_uid, now)
                value = RuntimeIntegrationBinding(
                    uuid4(), runtime_uid, runtime.agent_uid, request.selection.native(),
                    fence.receipt.operation.uid, now,
                )
                self._store.append(value)
                try:
                    result = RuntimeIntegrationView.from_native(value)
                except ValueError:
                    raise PersistenceError() from None
                fence.record_success(value.uid)
                return result
        except Exception as error:
            fence.record_failure(error)
            raise

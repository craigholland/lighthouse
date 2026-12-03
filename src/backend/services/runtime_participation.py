"""Carry a claimed fresh Owner participation mutation into its single write transaction."""
from uuid import UUID
from src.backend.domain.errors.runtime_presence import RuntimePresenceConflictError
from src.backend.domain.runtime_presence import ParticipationMode, RuntimeParticipation
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_participation import RuntimeParticipationStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.runtime_sessions import Counter, ProtocolModel
from src.backend.services.owner_write_fence import OwnerWriteFence


class ChangeParticipation(ProtocolModel):
    """Allow only the two Owner modes and an explicit compare-and-set version."""

    expected_version: Counter
    mode: ParticipationMode


class RuntimeParticipationAdmin:
    """Keep Owner intent independent of current Session, Agent and observation."""

    def __init__(self, store: RuntimeParticipationStore, registry: RegistryRepository,
                 transactions: TransactionManager) -> None:
        """Use the existing Registry and shared worker transaction."""
        self._store, self._registry, self._transactions = store, registry, transactions

    def change(self, runtime_uid: UUID, raw: bytes, fence: OwnerWriteFence) -> RuntimeParticipation:
        """Commit one exact version change and its success audit together."""
        expected = ChangeParticipation.model_validate_json(raw)
        try:
            control = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(control)
                self._registry.serialize()
                runtime = self._registry.runtime(runtime_uid, lock=True)
                if runtime is None:
                    raise RuntimePresenceConflictError()
                fence.require_final(control)
                if not self._store.change(runtime_uid, fence.receipt.operation.uid, raw):
                    raise RuntimePresenceConflictError()
                result = self._store.read(runtime_uid)
                if result is None or result.version != expected.expected_version+1 or result.mode is not expected.mode:
                    raise RuntimePresenceConflictError()
                fence.record_success(runtime_uid)
                return result
        except Exception as error:
            fence.record_failure(error)
            raise

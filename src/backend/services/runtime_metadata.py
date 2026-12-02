"""Compose bounded public views under the existing nonrenewing Owner read fence."""

from uuid import UUID

from src.backend.domain.errors.registry import RegistryNotFoundError
from src.backend.domain.runtime_authentication_metadata import AuthenticationOperationEvidence
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_enrollment_store import RuntimeEnrollmentStore
from src.backend.services.contracts.runtime_metadata_store import RuntimeMetadataStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.runtime_enrollment import MachineCertificateView, TransitionView
from src.backend.services.models.runtime_metadata import RuntimeAuthenticationView
from src.backend.services.owner_write_fence import OwnerSessionFence


class RuntimeMetadata:
    """Keep ordinary reads distinct from credential presentation or fresh approvals."""

    def __init__(self, store: RuntimeMetadataStore, enrollment: RuntimeEnrollmentStore,
                 registry: RegistryRepository, transactions: TransactionManager) -> None:
        """Use the worker's owned transactions and read-only repositories."""
        self._store,self._enrollment,self._registry,self._transactions = store,enrollment,registry,transactions

    def authentication(self, uid: UUID, fence: OwnerSessionFence) -> RuntimeAuthenticationView:
        """Show grants, keys, leases, proposal/transition history and audit without secrets."""
        context = fence.prepare_final()
        with self._transactions.transaction(read_only=True):
            fence.authority.require_in_scope(context,fence.digest,lock=False)
            runtime = self._registry.runtime(uid)
            if runtime is None:
                raise RegistryNotFoundError()
            now = self._registry.now()
            return RuntimeAuthenticationView(runtime_uid=uid,lifecycle=runtime.status,
                authority_epoch=context.authority_epoch,observed_at=now,authorizations=self._store.authorizations(uid),
                keys=self._store.keys(uid),sessions=self._store.leases(uid,context.authority_epoch,now),
                operations=self._store.operations(uid),
                transitions=tuple(TransitionView.from_transition(item) for item in self._store.transitions(uid)),
                audit=self._store.audits(uid))

    def certificate(self, uid: UUID, fence: OwnerSessionFence) -> MachineCertificateView:
        """Read one exact public leaf, without activating or probing it."""
        context = fence.prepare_final()
        with self._transactions.transaction(read_only=True):
            fence.authority.require_in_scope(context,fence.digest,lock=False)
            row = self._enrollment.certificate(uid,lock=False)
            if row is None:
                raise RegistryNotFoundError()
            return MachineCertificateView.from_certificate(row)

    def certificates(self, uid: UUID, fence: OwnerSessionFence) -> tuple[MachineCertificateView,...]:
        """Read current and historical public leaf evidence for an existing Machine."""
        context = fence.prepare_final()
        with self._transactions.transaction(read_only=True):
            fence.authority.require_in_scope(context,fence.digest,lock=False)
            if self._registry.machine(uid) is None:
                raise RegistryNotFoundError()
            return tuple(MachineCertificateView.from_certificate(item) for item in self._store.certificates(uid))

    def operation(self, uid: UUID, fence: OwnerSessionFence) -> AuthenticationOperationEvidence:
        """Read one original durable operation without granting recovery or replay."""
        context = fence.prepare_final()
        with self._transactions.transaction(read_only=True):
            fence.authority.require_in_scope(context,fence.digest,lock=False)
            data = self._store.operation(uid)
            if data is None:
                raise RegistryNotFoundError()
            return data

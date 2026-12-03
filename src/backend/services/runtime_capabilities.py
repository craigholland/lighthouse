"""Coordinate exact Owner publication without adapter self-declaration."""

from uuid import UUID

from src.backend.domain.errors.runtime_presence import RuntimePresenceConflictError
from src.backend.domain.runtime_capability_manifest import CapabilityPublication, ManifestSubject
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_capabilities import CapabilityManifestStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.runtime_capabilities import CapabilityPublicationInput, canonical_public_bytes
from src.backend.services.owner_write_fence import OwnerWriteFence


class CapabilityManifestAdmin:
    """Keep publication and its audit in the existing protected Owner transaction."""

    def __init__(self, store: CapabilityManifestStore, registry: RegistryRepository, transactions: TransactionManager) -> None:
        """Use the shared transaction; never write through the observer."""
        self._store, self._registry, self._transactions = store, registry, transactions

    def publish(self, subject: ManifestSubject, uid: UUID, raw: bytes, command: CapabilityPublicationInput,
                fence: OwnerWriteFence) -> CapabilityPublication:
        """Publish to one exact Registry subject and charge one fresh approval.

        Source-prefilled claims are not accepted until their observation
        validation is wired. A declaration confers no future authorization.
        """
        try:
            control = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(control)
                self._registry.serialize()
                selected = (self._registry.agent(uid, lock=True) if subject is ManifestSubject.AGENT
                            else self._registry.runtime(uid, lock=True))
                if selected is None or any(claim.source_kind != "owner" for claim in command.document.claims):
                    raise RuntimePresenceConflictError()
                fence.require_final(control)
                result = self._store.publish(
                    subject, uid, fence.receipt.operation.uid, raw,
                    canonical_public_bytes(command.document.model_dump(mode="json")),
                )
                if (result is None or result.ordinal != command.expected_high_water + 1
                        or result.document_digest != command.document.digest()):
                    raise RuntimePresenceConflictError()
                fence.record_success(result.revision_uid)
                return result
        except Exception as error:
            fence.record_failure(error)
            raise

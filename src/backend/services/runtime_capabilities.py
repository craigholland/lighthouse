"""Coordinate exact Owner publication without adapter self-declaration."""

from uuid import UUID

from src.backend.domain.errors.runtime_presence import RuntimePresenceConflictError
from src.backend.domain.runtime_capability_manifest import CapabilityEvidenceReceipt, CapabilityPublication, ManifestSubject
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_capabilities import CapabilityManifestStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.domain.runtime_capability_policy import VerificationProfile
from src.backend.services.models.runtime_capabilities import (
    CapabilityAcceptanceInput, CapabilityPublicationInput, CapabilityWithdrawalInput, canonical_public_bytes,
)
from src.backend.services.owner_write_fence import OwnerWriteFence


class CapabilityManifestAdmin:
    """Keep publication and its audit in the existing protected Owner transaction."""

    def __init__(self, store: CapabilityManifestStore, registry: RegistryRepository, transactions: TransactionManager) -> None:
        """Use the shared transaction; never write through the observer."""
        self._store, self._registry, self._transactions = store, registry, transactions

    def publish(self, subject: ManifestSubject, uid: UUID, raw: bytes, command: CapabilityPublicationInput,
                fence: OwnerWriteFence) -> CapabilityPublication:
        """Publish to one exact Registry subject and charge one fresh approval.

        Prefilled claims must match a presently eligible signed observation.
        A declaration confers no future authorization.
        """
        try:
            control = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(control)
                self._registry.serialize()
                selected = (self._registry.agent(uid, lock=True) if subject is ManifestSubject.AGENT
                            else self._registry.runtime(uid, lock=True))
                if selected is None:
                    raise RuntimePresenceConflictError()
                fence.require_final(control)
                for claim in command.document.claims:
                    if claim.sample_uid is None:
                        continue
                    candidates = self._store.observed_claims(subject,uid,claim.sample_uid,control.authority_epoch)
                    if not any(
                        (seen.name,seen.kind,seen.source_kind,seen.implementation_source,seen.description)
                        == (claim.name,claim.kind,claim.source_kind,claim.implementation_source,claim.description)
                        for seen in candidates
                    ):
                        raise RuntimePresenceConflictError()
                fence.require_final(control)
                result = self._store.publish(
                    subject, uid, fence.receipt.operation.uid, raw,
                    canonical_public_bytes(command.document.model_dump(mode="json")),
                )
                if (result is None or result.ordinal <= command.expected_high_water
                        or result.document_digest != command.document.digest()):
                    raise RuntimePresenceConflictError()
                fence.record_success(result.revision_uid)
                return result
        except Exception as error:
            fence.record_failure(error)
            raise


    def accept_evidence(self, uid: UUID, raw: bytes, command: CapabilityAcceptanceInput | CapabilityWithdrawalInput,
                        fence: OwnerWriteFence) -> CapabilityEvidenceReceipt:
        """Commit an exact result or withdrawal with its Owner audit, without performing any test."""
        try:
            if isinstance(command, CapabilityAcceptanceInput) and command.report.profile is VerificationProfile.DEMONSTRATION:
                raise RuntimePresenceConflictError()
            control = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(control)
                self._registry.serialize()
                receipt = self._store.append_evidence(
                    uid, fence.receipt.operation.uid, raw, withdraw=isinstance(command, CapabilityWithdrawalInput),
                )
                if receipt is None or receipt.revision_uid != uid or receipt.previous_uid != command.expected_verification_uid:
                    raise RuntimePresenceConflictError()
                fence.require_final(control)
                fence.record_success(receipt.uid)
                return receipt
        except Exception as error:
            fence.record_failure(error)
            raise

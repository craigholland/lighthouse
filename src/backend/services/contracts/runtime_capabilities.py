"""Declare only the capability storage operations consumed by the Owner service."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.runtime_capability_manifest import CapabilityEvidenceReceipt, CapabilityPublication, ManifestSubject, ObservedProposalClaim


class CapabilityManifestStore(Protocol):
    """Write within the caller's short, serialized Owner transaction.

    No repository opens, commits, retries, or audits independently. A stale
    head or unusable claimed operation returns None; a database failure raises
    PersistenceError. Reconcile an uncertain outer commit via the operation ID.
    """

    def observed_claims(self, subject: ManifestSubject, uid: UUID, sample_uid: UUID, epoch: int) -> tuple[ObservedProposalClaim, ...]:
        """Read only the exact current eligible sample; older observations yield no proposals."""
        ...

    def publish(self, subject: ManifestSubject, uid: UUID, operation_uid: UUID, raw: bytes,
                canonical_document: bytes) -> CapabilityPublication | None:
        """Commit exactly the claimed body and prior pointer, without granting access."""
        ...


    def append_evidence(self, revision_uid: UUID, operation_uid: UUID, raw: bytes, *,
                        withdraw: bool) -> CapabilityEvidenceReceipt | None:
        """Require the exact fresh Owner claim and latest criterion/scope predecessor."""
        ...

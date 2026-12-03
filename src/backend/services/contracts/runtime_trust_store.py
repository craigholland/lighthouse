"""Define the protected snapshot and reconciliation transaction seam."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.runtime_trust_inventory import Pass4TrustCapture, RuntimeRecoveryReceipt, RuntimeTrustInventory, TrustEntry


class ProtectedTrustReader(Protocol):
    """Read held public evidence and its measured digest, outside transactions."""

    def read(self) -> tuple[RuntimeTrustInventory, str]:
        """Hold closed if the exact external inventory is absent or invalid."""
        ...


class RuntimeTrustStore(Protocol):
    """Read public trust evidence and reconcile it within the installation gate.

    The caller has already validated the protected binding and owns the
    transaction. Hold the Registry lock after the exclusive installation lock.
    Never open or commit a second transaction or read protected files here.
    """

    def entries(self) -> tuple[TrustEntry, ...]:
        """Read every public lifecycle and fingerprint row or reject the export."""
        ...

    def pass4_capture(self, *, remaining: int) -> Pass4TrustCapture:
        """Read exact bounded public participation, manifest and evidence high-water summaries."""
        ...

    def reconcile(self, inventory: RuntimeTrustInventory, *, epoch: int,
                  operation_uid: UUID, digest: str, now: datetime) -> RuntimeRecoveryReceipt:
        """Retire prior authority, preserve lineage, import tombstones, and insert one receipt."""
        ...

    def receipt(self, operation_uid: UUID) -> RuntimeRecoveryReceipt | None:
        """Read the exact committed recovery digest for receipt-only continuation."""
        ...

    def cutoff(self, epoch: int) -> datetime | None:
        """Return the generation's earliest admissible Machine leaf issuance time."""
        ...

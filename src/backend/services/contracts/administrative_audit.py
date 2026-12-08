"""Define the atomic audit write consumed by administrative Services."""

from typing import Protocol

from src.backend.domain.administration import AdministrativeAudit


class AdministrativeAuditRepository(Protocol):
    """Append audit in the same injected worker-local Session as registry writes.

    RegistryService and RuntimeCredentialService consume this port. The MVP-02B
    PostgreSQL adapter inserts only, never commits, and raises PersistenceError
    on failure so the complete administrative transaction rolls back. It neither
    stores secrets nor performs external I/O.
    """

    def append(self, record: AdministrativeAudit) -> None:
        """Stage one audit record; success is confirmed only by outer commit."""
        ...

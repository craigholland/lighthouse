"""Application-owned append port for Owner security audit."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.owner_audit import AuditEntry, AuditEvent


class OwnerAuditStore(Protocol):
    """Persist typed audit events in the caller's explicit transaction."""

    def append(self, entry: AuditEntry) -> AuditEvent:
        """Append an entry with a database timestamp or raise PersistenceError."""
        ...

    def has_restore_latch(self, operation_uid: UUID, installation_uid: UUID) -> bool:
        """Read only the exact successful restore guard event."""
        ...

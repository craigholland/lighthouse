"""Store Owner-only Runtime participation without exposing a column update."""
from typing import Protocol
from uuid import UUID
from src.backend.domain.runtime_presence import RuntimeParticipation


class RuntimeParticipationStore(Protocol):
    """Mutate only through the existing claimed Owner exact-body capability."""

    def read(self, runtime_uid: UUID) -> RuntimeParticipation | None:
        """Read one authoritative mode independently of presence."""
        ...

    def change(self, runtime_uid: UUID, operation_uid: UUID, raw_body: bytes) -> bool:
        """Compare-and-set an exact already-claimed Owner request in the caller's scope."""
        ...

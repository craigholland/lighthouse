"""Explicit Owner admission check shared by credential write workflows."""

from typing import Protocol

from src.backend.domain.owner_security import ReadyOwnerControl


class OwnerMutationAuthority(Protocol):
    """Refresh external authority before entering a final write scope."""

    def prepare_final(self) -> ReadyOwnerControl:
        """Read the protected record outside a database transaction."""
        ...

    def require_final(self, control: ReadyOwnerControl) -> None:
        """Check this request's current Owner authority inside the transaction."""
        ...

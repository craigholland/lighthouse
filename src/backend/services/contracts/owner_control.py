"""Application-owned port for the operator-controlled admission record."""

from typing import Protocol

from src.backend.domain.owner_security import ReadyOwnerControl


class OwnerControlReader(Protocol):
    """Read a fresh protected record without changing it."""

    def read_ready(self) -> ReadyOwnerControl:
        """Return the validated ready view or raise OwnerRecoveryRequiredError."""
        ...

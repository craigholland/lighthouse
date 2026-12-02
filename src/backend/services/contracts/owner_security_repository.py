"""Application-owned persistence port for the singleton Owner security guard."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.owner_security import DatabaseIdentity, InstallationSecurity, SecurityMode


class OwnerSecurityStore(Protocol):
    """Read security state within an existing application transaction."""

    def current_database(self) -> DatabaseIdentity:
        """Measure the live PostgreSQL cluster and database identities."""
        ...

    def read(self, *, lock_for_admission: bool = False) -> InstallationSecurity | None:
        """Read guard state, optionally holding a shared lock until transaction end."""
        ...

    def read_for_transition(self) -> InstallationSecurity | None:
        """Hold the exclusive installation guard while replacing authority."""
        ...


    def admit_recovery(self, installation_uid: UUID) -> None:
        """Move a locked existing installation into recovery pending."""
        ...

    def activate(self, installation_uid: UUID, owner_uid: UUID, next_epoch: int,
                 *, mode: SecurityMode) -> None:
        """Activate only from the caller-held pending installation boundary."""
        ...

    def latch_restore(self, installation_uid: UUID, epoch: int) -> None:
        """Fence ordinary admission before a supported restoration."""
        ...

    def hold_abandoned_recovery(self, installation_uid: UUID) -> None:
        """Keep abandoned recovery safely blocked for the next authorized recovery."""
        ...

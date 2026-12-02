"""Application-owned persistence port for the singleton Owner security guard."""

from typing import Protocol

from src.backend.domain.owner_security import DatabaseIdentity, InstallationSecurity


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

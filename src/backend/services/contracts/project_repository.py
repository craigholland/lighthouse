"""Define ProjectService-owned storage capabilities in native domain vocabulary."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.project import Project


class ProjectRepository(Protocol):
    """Storage capability consumed through ProjectService constructor injection.

    Implementations store native Project objects, not Pydantic models. Callers
    provide new identities to add and existing identities to save. Each SQLite
    operation owns its transaction; this Protocol supplies no multi-call atomicity,
    concurrency control, ordering policy or universal storage-exception class.
    The composing caller owns implementation setup and resource cleanup.
    """

    def add(self, project: Project) -> None:
        """Store a new domain Project under its caller-supplied local UUID.

        Args:
            project: Native value with a new identity; input validation belongs upstream.

        Concrete storage may reject identity collisions and propagate storage failures.
        The service does not retry or substitute another repository on failure.
        """
        ...

    def get(self, project_id: UUID) -> Project | None:
        """Read one local identity without modifying storage.

        Args:
            project_id: UUID selected by the caller.

        Returns:
            The stored native Project, or None when absent; failures are not absence.
        """
        ...

    def list(self) -> tuple[Project, ...]:
        """Return all native Projects as a tuple, empty for a valid empty repository.

        No filtering, pagination or business ordering guarantee is specified.
        Operational failures must propagate rather than masquerade as an empty tuple.
        """
        ...

    def save(self, project: Project) -> None:
        """Replace the descriptive value for an existing Project identity.

        Args:
            project: Full replacement preserving the identity obtained by the service.

        The caller checks existence before saving; read/save are not one transaction.
        SQLite rejects a missing row with LookupError, while test storage is simpler.
        Storage failures propagate; no upsert policy is required for normal callers.
        """
        ...

    def delete(self, project_id: UUID) -> bool:
        """Remove the selected identity and report whether a row existed.

        Returns:
            True for a removed Project, False for absence. Operational failures raise.

        This supplies no cascading cleanup or soft-delete semantics.
        """
        ...

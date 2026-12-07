"""Define ProjectService-owned storage capabilities in native domain vocabulary."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.project import Project


class ProjectRepository(Protocol):
    """Storage capability consumed through ProjectService constructor injection.

    Implementations store native Project objects, not Pydantic models. Callers
    provide new local identities to add and existing identities to save. A numeric
    GitHub repository belongs to at most one Project, regardless of name or owner.
    A Project requires an existing Repo Account. Operations participate in the
    explicitly shared application transaction without independently committing.
    The transaction capability supplies multi-call atomicity; this repository
    supplies no ordering policy or general concurrency/retry framework.
    The composing caller owns implementation setup and resource cleanup.
    """

    def add(self, project: Project) -> None:
        """Store a new domain Project under its caller-supplied local UUID.

        Args:
            project: Native value with a new local UUID and permanent association.

        Raises:
            DuplicateRepositoryError: The numeric repository ID is already registered.
            ProjectRepoAccountNotFoundError: The local owning account does not exist.
            ValueError: The local UUID already exists, or the numeric ID is not a
                strict positive signed-64-bit integer.

        Enforce numeric repository uniqueness atomically, not only with a preflight
        lookup. Never overwrite collisions. Other operational/storage failures
        use the application persistence vocabulary and must not be reclassified as
        a business conflict.
        """
        ...

    def get(self, project_uid: UUID, *, for_update: bool = False) -> Project | None:
        """Read one local identity without modifying storage.

        Args:
            project_uid: UUID selected by the caller.
            for_update: Lock/refresh the row in a lifecycle write transaction.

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
        """Replace only name and description for an existing Project.

        Args:
            project: Replacement preserving local UUID, owner UUID, numeric repository
                identity and last-known repository full name exactly.

        Raises:
            ProjectNotFoundError: The selected local UUID is absent, including deletion
                between a service read and save. Never insert through this operation.
            ProjectAssociationError: Any repository/owner association field differs.
            ValueError: Numeric identity violates the same strict integer contract as add.

        Check association and write atomically. Reject mismatches without changing
        descriptive data. Service read/save calls share their explicit transaction;
        operational failures raise PersistenceError in the selected implementation.
        """
        ...

    def save_state(self, project: Project) -> None:
        """Stage only ACTIVE/INACTIVE on an existing, caller-locked Project.

        ProjectService consumes this in the same transaction as its audit. Preserve
        UID, repository/account association, name and description; reject changed
        non-state fields with ProjectAssociationError, absence with
        ProjectNotFoundError. Never insert, physically delete, commit or call I/O.
        """
        ...

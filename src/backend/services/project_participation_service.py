"""Own minimum ProjectRole definition and Runtime occupancy administration."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from src.backend.domain.administration import AdministrativeAudit, OwnerAuthority
from src.backend.domain.errors.messaging import CommunicationDeniedError, CommunicationNotFoundError
from src.backend.domain.errors.registry import RegistryConflictError
from src.backend.domain.project import ProjectState
from src.backend.domain.project_role import ProjectRole
from src.backend.domain.registry import RuntimeLifecycle
from src.backend.domain.role_assignment import RoleAssignment
from src.backend.services.contracts.administrative_audit import AdministrativeAuditRepository
from src.backend.services.contracts.project_participation import ProjectParticipationRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.project_participation import (
    ProjectParticipationView, ProjectRoleCreate, RoleAssignmentCreate,
)


class ProjectParticipationService:
    """Administer roles independently of connectivity, authentication or delivery.

    The authenticated Backend boundary supplies OwnerAuthority. PostgreSQL
    constraints settle concurrent occupancy; successful mutation/audit commits
    together before return. Release/replacement and lifecycle controls follow in
    MVP-06; this increment never silently displaces an existing occupant.
    """

    def __init__(
        self, repository: ProjectParticipationRepository, transactions: TransactionManager,
        audit: AdministrativeAuditRepository, *, clock: Callable[[], datetime] | None = None,
    ) -> None:
        """Inject one worker's repositories/transaction scope and optional UTC clock."""
        self._repository = repository
        self._transactions = transactions
        self._audit = audit
        self._clock = clock or (lambda: datetime.now(UTC))

    def _require_active(self, project_uid: UUID) -> None:
        """Validate current Project admission inside the caller's SQL scope."""
        state = self._repository.get_project_state(project_uid)
        if state is None:
            raise CommunicationNotFoundError("Project does not exist")
        if state is not ProjectState.ACTIVE:
            raise CommunicationDeniedError("Project is inactive")

    def create_role(self, request: ProjectRoleCreate, *, owner: OwnerAuthority) -> ProjectRole:
        """Create a configurable role and atomic audit, with no implicit assignment.

        Raises:
            CommunicationNotFoundError: The Project is absent.
            CommunicationDeniedError: The Project is inactive.
            PersistenceError: The write/audit commit fails or is unconfirmed.
        """
        role = ProjectRole(uuid4(), request.project_uid, request.name, request.description,
                           request.responsibilities, request.permissions)
        with self._transactions.transaction():
            self._require_active(role.project_uid)
            self._repository.add_role(role)
            self._audit.append(AdministrativeAudit(
                uuid4(), "project_role.create", owner.actor, role.uid, self._clock(),
            ))
        return role

    def assign(self, request: RoleAssignmentCreate, *, owner: OwnerAuthority) -> RoleAssignment:
        """Assign an ENABLED Runtime, including one currently disconnected.

        An identical existing open association returns unchanged without another
        audit. Either occupied side conflicts; there is no implicit reassignment.
        A failed audit or concurrent uniqueness conflict rolls back the write.
        """
        with self._transactions.transaction():
            role = self._repository.get_role(request.project_role_uid)
            runtime = self._repository.get_runtime(request.runtime_uid)
            if role is None or runtime is None:
                raise CommunicationNotFoundError("Role or Runtime does not exist")
            self._require_active(role.project_uid)
            if runtime.lifecycle is not RuntimeLifecycle.ENABLED:
                raise CommunicationDeniedError("Runtime is not enabled")
            occupant = self._repository.get_role_assignment(role.uid)
            occupied = self._repository.get_runtime_assignment(runtime.uid)
            if occupant is not None and occupant.runtime_uid == runtime.uid:
                return occupant
            if occupant is not None or occupied is not None:
                raise RegistryConflictError("Role or Runtime already has an open assignment")
            assignment = RoleAssignment(uuid4(), role.uid, runtime.uid, self._clock())
            self._repository.add_assignment(assignment)
            self._audit.append(AdministrativeAudit(
                uuid4(), "role.assign", owner.actor, assignment.uid, assignment.assigned_datetime,
            ))
        return assignment

    def snapshot(self, project_uid: UUID) -> ProjectParticipationView:
        """Read retained Owner context, including roles of an inactive Project.

        Returns:
            Current role definitions and open occupancy, with internal identities.

        Raises:
            CommunicationNotFoundError: The Project is absent.
            PersistenceError: Storage cannot reliably supply the snapshot.
        """
        with self._transactions.transaction(read_only=True):
            if self._repository.get_project_state(project_uid) is None:
                raise CommunicationNotFoundError("Project does not exist")
            roles = self._repository.list_roles(project_uid)
            assignments = tuple(
                assignment for role in roles
                if (assignment := self._repository.get_role_assignment(role.uid)) is not None
            )
            return ProjectParticipationView(project_uid=project_uid, roles=roles, assignments=assignments)

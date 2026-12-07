"""Own minimum ProjectRole definition and Runtime occupancy administration."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from src.backend.domain.errors import messages as error_messages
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
    ProjectParticipationView, ProjectRoleCreate, RoleAssignmentCreate, RoleAssignmentReplace,
)


class ProjectParticipationService:
    """Administer roles independently of connectivity, authentication or delivery.

    The authenticated Backend boundary supplies OwnerAuthority. PostgreSQL
    constraints settle concurrent occupancy; successful mutation/audit commits
    together before return. Explicit replacement names the expected association;
    ordinary assignment never silently displaces an existing occupant.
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

    def _require_active(self, project_uid: UUID, *, for_update: bool = False) -> None:
        """Validate current Project admission inside the caller's SQL scope."""
        state = self._repository.get_project_state(project_uid, for_update=for_update)
        if state is None:
            raise CommunicationNotFoundError(error_messages.PROJECT_DOES_NOT_EXIST)
        if state is not ProjectState.ACTIVE:
            raise CommunicationDeniedError(error_messages.PROJECT_IS_INACTIVE)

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
            runtime = self._repository.get_runtime(request.runtime_uid, for_update=True)
            if role is None or runtime is None:
                raise CommunicationNotFoundError(error_messages.ROLE_OR_RUNTIME_DOES_NOT_EXIST)
            self._require_active(role.project_uid, for_update=True)
            if runtime.lifecycle is not RuntimeLifecycle.ENABLED:
                raise CommunicationDeniedError(error_messages.RUNTIME_IS_NOT_ENABLED)
            occupant = self._repository.get_role_assignment(role.uid)
            occupied = self._repository.get_runtime_assignment(runtime.uid)
            if occupant is not None and occupant.runtime_uid == runtime.uid:
                return occupant
            if occupant is not None or occupied is not None:
                raise RegistryConflictError(error_messages.ROLE_OR_RUNTIME_ALREADY_HAS_AN_OPEN_ASSIGNMENT)
            assignment = RoleAssignment(uuid4(), role.uid, runtime.uid, self._clock())
            self._repository.add_assignment(assignment)
            self._audit.append(AdministrativeAudit(
                uuid4(), "role.assign", owner.actor, assignment.uid, assignment.assigned_datetime,
            ))
        return assignment

    def release(self, assignment_uid: UUID, *, owner: OwnerAuthority) -> RoleAssignment:
        """Close one retained association once, including for an inactive Project."""
        with self._transactions.transaction():
            assignment = self._repository.get_assignment(assignment_uid, for_update=True)
            if assignment is None:
                raise CommunicationNotFoundError(error_messages.ROLEASSIGNMENT_DOES_NOT_EXIST)
            if not assignment.active:
                return assignment
            released = assignment.release(self._clock())
            self._repository.save_assignment(released)
            self._audit.append(AdministrativeAudit(uuid4(), "role.release", owner.actor,
                                                  assignment.uid, released.released_datetime))
            return released

    def replace_assignment(self, request: RoleAssignmentReplace, *, owner: OwnerAuthority) -> RoleAssignment:
        """Atomically replace the expected occupant with an eligible free Runtime.

        Backend locking order is candidate Runtime, Project, expected assignment.
        Retirement uses Runtime then assignment. Occupied/ineligible candidates
        conflict without closing either association or leaving an audit. A stale
        replacement request conflicts; refresh the retained snapshot to reconcile.
        """
        with self._transactions.transaction():
            candidate = self._repository.get_runtime(request.runtime_uid, for_update=True)
            role = self._repository.get_role(request.project_role_uid)
            if candidate is None or role is None:
                raise CommunicationNotFoundError(error_messages.ROLE_OR_RUNTIME_DOES_NOT_EXIST)
            self._require_active(role.project_uid, for_update=True)
            current = self._repository.get_role_assignment(role.uid)
            if current is None or current.uid != request.expected_assignment_uid:
                raise RegistryConflictError(error_messages.ROLEASSIGNMENT_CHANGED_REFRESH_BEFORE_REPLACING)
            current = self._repository.get_assignment(current.uid, for_update=True)
            if current is None or not current.active:
                raise RegistryConflictError(error_messages.ROLEASSIGNMENT_IS_NO_LONGER_OPEN)
            if candidate.lifecycle is not RuntimeLifecycle.ENABLED:
                raise CommunicationDeniedError(error_messages.REPLACEMENT_RUNTIME_IS_NOT_ENABLED)
            if current.runtime_uid == candidate.uid:
                return current
            if self._repository.get_runtime_assignment(candidate.uid) is not None:
                raise RegistryConflictError(error_messages.REPLACEMENT_RUNTIME_ALREADY_HAS_AN_OPEN_ASSIGNMENT)
            now = self._clock()
            self._repository.save_assignment(current.release(now))
            replacement = RoleAssignment(uuid4(), role.uid, candidate.uid, now)
            self._repository.add_assignment(replacement)
            self._audit.append(AdministrativeAudit(uuid4(), "role.replace", owner.actor, replacement.uid, now,
                                                  detail=f"Released RoleAssignment {current.uid}"))
            return replacement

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
                raise CommunicationNotFoundError(error_messages.PROJECT_DOES_NOT_EXIST)
            roles = self._repository.list_roles(project_uid)
            assignments = tuple(
                assignment for role in roles
                if (assignment := self._repository.get_role_assignment(role.uid)) is not None
            )
            return ProjectParticipationView(project_uid=project_uid, roles=roles, assignments=assignments)

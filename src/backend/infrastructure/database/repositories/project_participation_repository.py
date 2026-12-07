"""Map ProjectRole definitions and globally unique open assignments."""

from datetime import UTC
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import CommunicationNotFoundError
from src.backend.domain.errors.registry import RegistryConflictError
from src.backend.domain.permissions.message import Message as MessagePermission
from src.backend.domain.project import ProjectState
from src.backend.domain.project_role import ProjectRole
from src.backend.domain.registry import AgentRuntime
from src.backend.domain.role_assignment import RoleAssignment
from src.backend.infrastructure.database.models.communication_records import ProjectRoleRecord, RoleAssignmentRecord
from src.backend.infrastructure.database.repositories._operations import operation
from src.backend.infrastructure.database.models.project_record import ProjectRecord
from src.backend.infrastructure.database.repositories.registry_repository import RegistryRepository


def _role(row: ProjectRoleRecord) -> ProjectRole:
    """Reconstitute native role definitions and canonical permission members."""
    return ProjectRole(
        row.uid, row.project_uid, row.name, row.description, tuple(row.responsibilities),
        frozenset(MessagePermission(value) for value in row.permissions),
    )


def _assignment(row: RoleAssignmentRecord) -> RoleAssignment:
    """Retain immutable association history with native UTC times."""
    return RoleAssignment(
        row.uid, row.project_role_uid, row.runtime_uid, row.assigned_datetime.astimezone(UTC),
        row.released_datetime.astimezone(UTC) if row.released_datetime else None,
    )


class ProjectParticipationRepository:
    """Use one worker's Session without starting or committing a transaction."""

    def __init__(self, session: Session, registry: RegistryRepository) -> None:
        """Inject the worker Session and reuse the existing Runtime mapping."""
        self._session = session
        self._registry = registry

    def get_project_state(self, project_uid: UUID, *, for_update: bool = False) -> ProjectState | None:
        """Read only authorized Project state, distinguishing absence from failure."""
        with operation(self._session):
            query = select(ProjectRecord.state).where(ProjectRecord.uid == project_uid)
            if for_update:
                query = query.with_for_update()
            value = self._session.scalar(query)
            return ProjectState(value) if value is not None else None

    def get_runtime(self, runtime_uid: UUID, *, for_update: bool = False) -> AgentRuntime | None:
        """Read existing Runtime administrative state independently of Session."""
        return self._registry.get_runtime(runtime_uid, for_update=for_update)

    def get_role(self, role_uid: UUID) -> ProjectRole | None:
        """Return a single native role definition or genuine absence."""
        with operation(self._session):
            query = select(ProjectRoleRecord).where(ProjectRoleRecord.uid == role_uid)
            row = self._session.scalar(query)
            return _role(row) if row is not None else None

    def list_roles(self, project_uid: UUID) -> tuple[ProjectRole, ...]:
        """Read definitions in a deterministic order within one Project."""
        with operation(self._session):
            rows = self._session.scalars(
                select(ProjectRoleRecord).where(ProjectRoleRecord.project_uid == project_uid)
                .order_by(ProjectRoleRecord.name, ProjectRoleRecord.uid),
            )
            return tuple(_role(row) for row in rows)

    def _open_assignment(self, predicate) -> RoleAssignment | None:
        """Find exactly one retained assignment that has no release time."""
        with operation(self._session):
            row = self._session.scalar(select(RoleAssignmentRecord).where(
                predicate, RoleAssignmentRecord.released_datetime.is_(None),
            ))
            return _assignment(row) if row is not None else None

    def get_role_assignment(self, role_uid: UUID) -> RoleAssignment | None:
        """Read open occupancy by ProjectRole UID."""
        return self._open_assignment(RoleAssignmentRecord.project_role_uid == role_uid)

    def get_runtime_assignment(self, runtime_uid: UUID) -> RoleAssignment | None:
        """Read open occupancy by Runtime UID across all Projects."""
        return self._open_assignment(RoleAssignmentRecord.runtime_uid == runtime_uid)

    def add_role(self, role: ProjectRole) -> None:
        """Insert a Backend-owned role definition without overwriting its identity."""
        with operation(self._session):
            try:
                self._session.execute(insert(ProjectRoleRecord).values(
                    uid=role.uid, project_uid=role.project_uid, name=role.name, description=role.description,
                    responsibilities=list(role.responsibilities), permissions=sorted(role.permissions),
                ))
            except IntegrityError as error:
                if getattr(getattr(error.orig, "diag", None), "constraint_name", None) == "pk_project_roles":
                    raise RegistryConflictError(error_messages.PROJECTROLE_IDENTITY_IS_ALREADY_PRESENT) from None
                raise

    def add_assignment(self, assignment: RoleAssignment) -> None:
        """Stage an assignment, leaving the uniqueness failure in the outer scope."""
        with operation(self._session):
            try:
                self._session.execute(insert(RoleAssignmentRecord).values(
                    uid=assignment.uid, project_role_uid=assignment.project_role_uid,
                    runtime_uid=assignment.runtime_uid, assigned_datetime=assignment.assigned_datetime,
                    released_datetime=assignment.released_datetime,
                ))
            except IntegrityError as error:
                constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
                if constraint in ("uq_role_assignments_open_role", "uq_role_assignments_open_runtime",
                                  "pk_role_assignments"):
                    raise RegistryConflictError(error_messages.ROLE_OR_RUNTIME_ALREADY_HAS_AN_OPEN_ASSIGNMENT) from None
                raise

    def get_assignment(self, assignment_uid: UUID, *, for_update: bool = False) -> RoleAssignment | None:
        """Read retained occupancy by identity, optionally locking it before closure."""
        with operation(self._session):
            query = select(RoleAssignmentRecord).where(RoleAssignmentRecord.uid == assignment_uid)
            if for_update:
                query = query.with_for_update().execution_options(populate_existing=True)
            row = self._session.scalar(query)
            return None if row is None else _assignment(row)

    def save_assignment(self, assignment: RoleAssignment) -> None:
        """Close only the same open retained assignment in the caller's transaction."""
        row = RoleAssignmentRecord
        with operation(self._session):
            result = self._session.execute(update(row).where(
                row.uid == assignment.uid,
                row.project_role_uid == assignment.project_role_uid,
                row.runtime_uid == assignment.runtime_uid,
                row.assigned_datetime == assignment.assigned_datetime,
                row.released_datetime.is_(None),
            ).values(released_datetime=assignment.released_datetime).returning(row.uid))
            if result.scalar_one_or_none() is None:
                if self.get_assignment(assignment.uid) is None:
                    raise CommunicationNotFoundError(error_messages.ROLEASSIGNMENT_DOES_NOT_EXIST)
                raise RegistryConflictError(error_messages.ROLEASSIGNMENT_IS_NO_LONGER_OPEN)

"""Share current Project/role checks without holding resources or owning Sessions."""

from uuid import UUID

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import CommunicationDeniedError, CommunicationNotFoundError
from src.backend.domain.project import ProjectState
from src.backend.domain.project_role import ProjectRole
from src.backend.domain.role_assignment import RoleAssignment
from src.backend.services.contracts.project_participation import ProjectParticipationRepository
from src.backend.services.contracts.runtime_participation import NodeRepository
from src.backend.services.models.runtime_participation import RuntimeAccessView


def project_scope(roles: ProjectParticipationRepository, project_uid: UUID, *, active: bool = True) -> None:
    """Validate existence/activity without reading the Project's repository association."""
    state = roles.get_project_state(project_uid)
    if state is None:
        raise CommunicationNotFoundError(error_messages.PROJECT_DOES_NOT_EXIST)
    if active and state is not ProjectState.ACTIVE:
        raise CommunicationDeniedError(error_messages.PROJECT_IS_INACTIVE)


def current_runtime(nodes: NodeRepository, access: RuntimeAccessView) -> None:
    """Revalidate current public authority inside the final SQL scope after Redis."""
    configuration = nodes.get_configuration()
    authority = nodes.get_authority(access.runtime_uid)
    if (configuration is None or authority is None
            or not authority.permits(configuration.node.uid, access.credential_uid)):
        raise CommunicationDeniedError(error_messages.RUNTIME_AUTHORITY_CHANGED)


def current_role(
    roles: ProjectParticipationRepository, nodes: NodeRepository, access: RuntimeAccessView,
    project_uid: UUID, permission: str, *, active: bool = True,
) -> tuple[ProjectRole, RoleAssignment]:
    """Require exact current assignment, Project and declared permission membership.

    Call after RuntimeParticipationService.get_access and within a new SQL scope.
    This is current Project authority; historical receipt correlation uses a
    separate narrow path and never calls this to grant a former occupant access.
    """
    current_runtime(nodes, access)
    project_scope(roles, project_uid, active=active)
    assignment = roles.get_runtime_assignment(access.runtime_uid)
    role = roles.get_role(assignment.project_role_uid) if assignment is not None else None
    if (assignment is None or role is None or role.project_uid != project_uid
            or permission not in role.permissions):
        raise CommunicationDeniedError(error_messages.CURRENT_PROJECTROLE_DOES_NOT_PERMIT_THIS_OPERATION)
    return role, assignment

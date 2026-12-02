"""Register a freshly verified repository through the existing Project creation path."""

from src.backend.domain.errors.github import FlowError
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.contracts.authorization_binding_repository import AuthorizationBindingRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.project import ProjectCreate, ProjectModel
from src.backend.services.models.repository import ProjectRegistration
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_service import RepoAccountService
from src.backend.services.owner_write_fence import OwnerWriteFence
from src.backend.services.repository_discovery import RepositoryDiscoveryService


class ProjectRegistrationService:
    """Own fresh repository eligibility without duplicating CRUD or credential policy.

    Each Save performs new authorization and complete repository observation. No
    selection cache or client-supplied name establishes GitHub identity. PostgreSQL's
    unique repository constraint arbitrates competing creation requests.
    """

    def __init__(self, discovery: RepositoryDiscoveryService, authorization: AccountAuthorizationService):
        """Retain explicit observation and generation-check owners without I/O."""
        self._discovery = discovery
        self._authorization = authorization

    def register(self, project: ProjectRegistration, accounts: RepoAccountService, bindings: AuthorizationBindingRepository, projects: ProjectService, *, transactions: TransactionManager, owner_fence: OwnerWriteFence | None = None) -> ProjectModel:
        """Revalidate Save eligibility and return the confirmed persisted Project output.

        Args:
            project: Selected account/repository identity and desired descriptive text.
            accounts: Request-owned registered-account service.
            bindings: Request-owned retained-authorization capability.
            projects: Existing canonical Project creation owner.
            transactions: Explicit capability shared by the participating repositories.

        Raises:
            FlowError: Repository is inaccessible, archived or authorization changed.
            DuplicateRepositoryError: A Project already owns the repository identity.

        Other provider, protected-store and persistence errors propagate. A lost
        persistence acknowledgement is never retried or reported as success. The
        final local check cannot make provider/vault/database operations atomic.
        """
        options = {"owner_fence": owner_fence} if owner_fence else {}
        access, repositories = self._discovery.observe(
            project.repo_account_uid, accounts, bindings, transactions=transactions, **options,
        )
        repository = next((row for row in repositories if row.github_repository_id == project.github_repository_id), None)
        if repository is None:
            raise FlowError("repository_inaccessible")
        if repository.archived:
            raise FlowError("repository_archived")
        creation = ProjectCreate(repo_account_uid=project.repo_account_uid, github_repository_id=repository.github_repository_id, github_repository=repository.full_name, name=project.name, description=project.description)
        self._authorization.ensure_current(access, accounts, bindings, transactions=transactions)
        control = owner_fence.prepare_final() if owner_fence else None
        with transactions.transaction():
            if owner_fence:
                owner_fence.require_final(control)
            self._authorization.ensure_database_current(access, accounts, bindings, transactions=transactions)
            saved = projects.create(creation)
            if owner_fence:
                owner_fence.record_success(saved.uid)
            return saved

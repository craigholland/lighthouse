"""Observe authorized repositories and classify selection through existing Project storage."""

import time
from uuid import UUID

from src.backend.domain.errors.github import FlowError, ProviderError
from src.backend.domain.github.authorization import VerifiedAccountAccess
from src.backend.domain.github.repository import GithubRepository
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.contracts.authorization_binding_repository import AuthorizationBindingRepository
from src.backend.services.contracts.github_provider import GithubProvider
from src.backend.services.contracts.owner_mutation_authority import OwnerMutationAuthority
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.repository import RepositorySelection
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_service import RepoAccountService


class RepositoryDiscoveryService:
    """Own current observation, owner scoping, archive exclusion and registration status.

    Provider and authorization capabilities are explicit. Results are not cached as
    Save authority. The nominal 45-second elapsed gate checks admission/results;
    underlying blocking I/O can overrun it but late results never become success.
    """

    def __init__(self, authorization: AccountAuthorizationService, provider: GithubProvider | None, *, monotonic=time.monotonic):
        """Retain injected verifier/provider/elapsed clock without performing I/O."""
        self._authorization = authorization
        self._provider = provider
        self._monotonic = monotonic

    def _check_budget(self, started: float) -> None:
        """Reject an expired observation budget without claiming to interrupt blocking I/O."""
        if self._monotonic() - started >= 45:
            raise ProviderError("unavailable")

    def observe(self, repo_account_uid: UUID, accounts: RepoAccountService, bindings: AuthorizationBindingRepository, *, transactions: TransactionManager, owner_fence: OwnerMutationAuthority | None = None) -> tuple[VerifiedAccountAccess, tuple[GithubRepository, ...]]:
        """Return fresh backend-only authorization and complete repository observations.

        Missing/unusable account authorization, provider and storage failures propagate.
        Scope/duplicate inconsistencies are failures, never partial or empty success.
        The protected generation and elapsed budget are rechecked after provider I/O.
        """
        started = self._monotonic()
        if self._provider is None:
            raise FlowError("unconfigured")
        options = {"owner_fence": owner_fence} if owner_fence else {}
        access = self._authorization.authorize(
            repo_account_uid, accounts, bindings, transactions=transactions, **options,
        )
        self._check_budget(started)
        repositories = self._provider.repositories(access.tokens.access_token, access.owner)
        self._check_budget(started)
        if len({row.github_repository_id for row in repositories}) != len(repositories) or any(row.github_owner_id != access.owner.github_id for row in repositories):
            raise ProviderError("invalid_response")
        self._authorization.ensure_current(access, accounts, bindings, transactions=transactions)
        self._check_budget(started)
        return access, repositories

    def discover(self, repo_account_uid: UUID, accounts: RepoAccountService, bindings: AuthorizationBindingRepository, projects: ProjectService, *, transactions: TransactionManager, owner_fence: OwnerMutationAuthority | None = None) -> tuple[RepositorySelection, ...]:
        """Return alphabetical unarchived selections, keeping existing registrations visible.

        Status uses stable numeric identity across every Project, including renamed
        repositories or different owner associations. Exact native IDs are retained;
        JSON serialization alone uses decimal strings. Failed storage is not emptiness.
        """
        started = self._monotonic()
        options = {"owner_fence": owner_fence} if owner_fence else {}
        access, repositories = self.observe(
            repo_account_uid, accounts, bindings, transactions=transactions, **options,
        )
        registered = {project.github_repository_id: project.uid for project in projects.list()}
        self._authorization.ensure_current(access, accounts, bindings, transactions=transactions)
        result = tuple(RepositorySelection(github_repository_id=row.github_repository_id, github_owner_id=row.github_owner_id, name=row.name, full_name=row.full_name, description=row.description, private=row.private, already_registered=row.github_repository_id in registered, project_uid=registered.get(row.github_repository_id)) for row in sorted(repositories, key=lambda row: (row.name.casefold(), row.name, row.github_repository_id)) if not row.archived)
        self._check_budget(started)
        return result

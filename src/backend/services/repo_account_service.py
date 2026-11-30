"""Coordinate local repository-owner metadata without provider authorization policy."""

from uuid import UUID, uuid4

from src.backend.domain.repo_account import RepoAccount
from src.backend.services.models.repo_account import RepoAccountCreate, RepoAccountModel
from src.backend.services.contracts.repo_account_repository import RepoAccountRepository
from src.backend.services.contracts.transaction import TransactionManager


class RepoAccountService:
    """Own account metadata create/get/list through a constructor-injected port.

    Inputs/outputs are Pydantic service representations; persistence receives
    native RepoAccount values. The service generates local identity but performs
    no provider discovery, access check, editing or credential management.
    Registration supplies verified input separately; repository failures propagate.
    """

    def __init__(self, repository: RepoAccountRepository, transactions: TransactionManager) -> None:
        """Retain a caller-owned repository without acquiring storage resources.

        Args:
            repository: Metadata storage capability; setup/cleanup belong to its caller.
            transactions: Explicit short boundary sharing the repository's session.
        """
        self._repository = repository
        self._transactions = transactions

    def create(self, account: RepoAccountCreate) -> RepoAccountModel:
        """Generate one local UUID, persist native metadata and return service output.

        Args:
            account: Validated metadata; this operation does not prove its authorization.

        Duplicate/storage errors propagate. The service never silently replaces an
        existing repository owner or substitutes mock persistence.
        """
        domain_account = RepoAccount(
            uid=uuid4(),
            github_id=account.github_id,
            login=account.login,
            account_type=account.account_type,
            label=account.label,
        )
        with self._transactions.transaction():
            self._repository.add(domain_account)
            return RepoAccountModel.model_validate(domain_account)

    def get(self, repo_account_uid: UUID) -> RepoAccountModel | None:
        """Return validated stored metadata for a local UUID, or None for absence.

        Storage and output-validation failures propagate; metadata is not access health.
        """
        with self._transactions.transaction(read_only=True):
            account = self._repository.get(repo_account_uid)
            return None if account is None else RepoAccountModel.model_validate(account)

    def list(self) -> tuple[RepoAccountModel, ...]:
        """Return all metadata as a model tuple without provider calls or ordering policy.

        Failed reads propagate rather than appearing as a successful empty result.
        """
        with self._transactions.transaction(read_only=True):
            return tuple(RepoAccountModel.model_validate(account) for account in self._repository.list())

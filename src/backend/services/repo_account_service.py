"""Create and read local account metadata through an injected repository."""

from uuid import UUID, uuid4

from src.backend.domain.repo_account import RepoAccount
from src.backend.services.models.repo_account import RepoAccountCreate, RepoAccountModel
from src.backend.services.contracts.repo_account_repository import RepoAccountRepository


class RepoAccountService:
    def __init__(self, repository: RepoAccountRepository) -> None:
        self._repository = repository

    def create(self, account: RepoAccountCreate) -> RepoAccountModel:
        domain_account = RepoAccount(
            id=uuid4(),
            github_id=account.github_id,
            login=account.login,
            account_type=account.account_type,
            label=account.label,
        )
        self._repository.add(domain_account)
        return RepoAccountModel.model_validate(domain_account)

    def get(self, account_id: UUID) -> RepoAccountModel | None:
        account = self._repository.get(account_id)
        return None if account is None else RepoAccountModel.model_validate(account)

    def list(self) -> tuple[RepoAccountModel, ...]:
        return tuple(RepoAccountModel.model_validate(account) for account in self._repository.list())

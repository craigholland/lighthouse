"""Registration output wrapping a Pydantic account model; not a pure domain value."""

from dataclasses import dataclass

from src.backend.services.models.repo_account import RepoAccountModel


@dataclass(frozen=True, slots=True)
class RegistrationResult:
    account: RepoAccountModel
    already_registered: bool
    checked_at: float
    warning: str = ""

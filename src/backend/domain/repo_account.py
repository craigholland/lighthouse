"""A stored GitHub repository owner, independent of authorization."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RepoAccount:
    id: UUID
    github_id: int
    login: str
    account_type: Literal["user", "organization"]
    label: str = ""

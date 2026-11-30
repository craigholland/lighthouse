"""GitHub application, authorizing-user and repository-owner identities."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class GithubApp:
    id: int
    client_id: str
    slug: str


@dataclass(frozen=True, slots=True)
class GithubUser:
    id: int
    login: str


@dataclass(frozen=True, slots=True)
class GithubOwner:
    installation_id: int
    github_id: int
    login: str
    account_type: Literal["user", "organization"]

"""Native authorization grants, protected token values, bindings and verified evidence."""

from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from src.backend.domain.github.identity import GithubApp, GithubOwner, GithubUser


@dataclass(frozen=True, slots=True)
class DeviceGrant:
    device_code: str = field(repr=False)
    user_code: str
    verification_uri: str
    expires_in: int
    interval: int


@dataclass(frozen=True, slots=True)
class GithubTokens:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_at: float
    refresh_expires_at: float


@dataclass(frozen=True, slots=True)
class AuthorizationBinding:
    account_id: UUID
    github_user_id: int
    github_app_id: int
    installation_id: int
    client_id: str
    credential_key: str
    authorized_at: float
    refresh_state: Literal["ready", "refreshing", "attention"] = "ready"


@dataclass(frozen=True, slots=True)
class VerifiedSelection:
    app: GithubApp
    user: GithubUser
    owner: GithubOwner
    tokens: GithubTokens = field(repr=False)

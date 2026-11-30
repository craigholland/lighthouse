"""Narrow GitHub authorization capabilities owned by their application consumers."""

from dataclasses import dataclass, field
from typing import Literal, Protocol
from uuid import UUID


class ProviderError(Exception):
    """A classified provider failure; never include a raw response or secret."""

    def __init__(self, kind: str, retry_after: int = 0):
        super().__init__(kind)
        self.kind = kind
        self.retry_after = retry_after


class CredentialError(Exception):
    """Protected credential storage failed; no plaintext fallback exists."""


class FlowError(Exception):
    """A public, classified application outcome translated at the HTTP boundary."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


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


class GithubProvider(Protocol):
    def application(self) -> GithubApp: ...
    def begin(self) -> DeviceGrant: ...
    def exchange(self, device_code: str) -> GithubTokens: ...
    def refresh(self, refresh_token: str) -> GithubTokens: ...
    def user(self, access_token: str) -> GithubUser: ...
    def owners(self, access_token: str, app_id: int) -> tuple[GithubOwner, ...]: ...


class CredentialStore(Protocol):
    @property
    def available(self) -> bool: ...
    def put(self, key: str, tokens: GithubTokens) -> None: ...
    def get(self, key: str) -> GithubTokens | None: ...
    def delete(self, key: str) -> None: ...


class AuthorizationBindingRepository(Protocol):
    def get(self, account_id: UUID) -> AuthorizationBinding | None: ...
    def save(self, binding: AuthorizationBinding) -> None: ...
    def claim_refresh(self, account_id: UUID, credential_key: str) -> bool: ...
    def finish_refresh(self, account_id: UUID, credential_key: str, *, succeeded: bool) -> bool: ...

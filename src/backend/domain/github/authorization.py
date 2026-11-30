"""Own backend-only authorization values, binding metadata and verified evidence.

Secret-bearing native values are independent of frameworks and storage.
Their redacted repr is not permission to serialize or log their fields.
"""

from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from src.backend.domain.github.identity import GithubApp, GithubOwner, GithubUser


@dataclass(frozen=True, slots=True)
class DeviceGrant:
    """A provider-issued device grant retained by a temporary backend attempt.

    Attributes:
        device_code: Exchange credential; excluded from repr and public responses.
        user_code: Short code intended for the human authorization screen.
        verification_uri: Provider verification location, checked by the adapter.
        expires_in: Provider lifetime in seconds, relative to issuance.
        interval: Minimum polling interval in seconds.

    The value itself schedules no polling and enforces no URL or expiry policy.
    """

    device_code: str = field(repr=False)
    user_code: str
    verification_uri: str
    expires_in: int
    interval: int


@dataclass(frozen=True, slots=True)
class GithubTokens:
    """An expiring access/refresh pair confined to trusted backend use.

    Attributes:
        access_token: Provider access credential, excluded from repr.
        refresh_token: Rotating refresh credential, excluded from repr.
        expires_at: Access-token expiry as Unix-epoch seconds.
        refresh_expires_at: Refresh-token expiry as Unix-epoch seconds.

    Frozen/slotted storage does not encrypt fields. Protected retention belongs
    to the credential adapter; these values must not enter public API models.
    """

    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_at: float
    refresh_expires_at: float


@dataclass(frozen=True, slots=True)
class AuthorizationBinding:
    """Non-secret metadata associating an account with one authorization.

    Attributes:
        uid: Independent immutable local identity of this persistent binding record.
        repo_account_uid: Local RepoAccount UUID.
        github_user_id: Stable identity of the authorizing person.
        github_app_id: Verified GitHub App identity.
        installation_id: Installation permitting access to the owner.
        client_id: Public client identifier associated with the retained tokens.
        credential_key: Opaque protected-store reference, not a token.
        authorized_at: Evidence-check time in Unix-epoch seconds.
        refresh_state: Ready, claimed-for-refresh, or attention-required metadata.

    A stored binding is not a current access-health guarantee. Its default ready
    state records retention workflow state, not automatic provider verification.
    """

    uid: UUID
    repo_account_uid: UUID
    github_user_id: int
    github_app_id: int
    installation_id: int
    client_id: str
    credential_key: str
    authorized_at: float
    refresh_state: Literal["ready", "refreshing", "attention"] = "ready"


@dataclass(frozen=True, slots=True)
class VerifiedAccountAccess:
    """Temporary backend-only evidence for one currently authorized owner operation.

    Attributes:
        binding: Exact persistent identity/metadata/generation observed during checks.
        owner: Installation owner verified for the binding's App and authorizing user.
        tokens: Protected generation used by the operation; excluded from repr.

    This observation has no independent record uid and grants no permanent access.
    Consumers recheck binding/generation/expiry after provider work. It must never
    be serialized as public service output or retained in frontend state.
    """

    binding: AuthorizationBinding
    owner: GithubOwner
    tokens: GithubTokens = field(repr=False)


@dataclass(frozen=True, slots=True)
class VerifiedSelection:
    """Evidence admitted after fresh user/owner checks for one Save.

    Attributes:
        app: App identity retained from verification at attempt start.
        user: Verified authorizing person, distinct from the selected owner.
        owner: Eligible installation owner selected through an opaque candidate.
        tokens: Backend-only pair, excluded from repr.

    The record supplies no validation on construction. Its trusted meaning comes
    from the service's selection context and must not be inferred from its type.
    """

    app: GithubApp
    user: GithubUser
    owner: GithubOwner
    tokens: GithubTokens = field(repr=False)

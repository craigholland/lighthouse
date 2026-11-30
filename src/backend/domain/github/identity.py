"""Own native App, authorizing-user and installation-owner identities.

These backend values have no transport, validation-framework or credential
storage dependency. Their constructors do not verify provider evidence.
"""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class GithubApp:
    """The configured application identity verified by the provider adapter.

    Attributes:
        id: Numeric GitHub App identity, distinct from a user or installation ID.
        client_id: Public OAuth client identifier, not a client secret.
        slug: Public App URL slug used for the installation link.
    """

    id: int
    client_id: str
    slug: str


@dataclass(frozen=True, slots=True)
class GithubUser:
    """The authorizing person's verified provider identity.

    Attributes:
        id: Stable numeric GitHub user identity used for binding checks.
        login: Observed mutable login, used for presentation rather than keys.

    This value does not imply that the person owns a selected organization.
    """

    id: int
    login: str


@dataclass(frozen=True, slots=True)
class GithubOwner:
    """An eligible repository owner observed through an App installation.

    Attributes:
        installation_id: Installation permitting access for the configured App.
        github_id: Stable provider identity of the repository-owning account.
        login: Observed owner login for presentation and metadata creation.
        account_type: Canonical personal-user or organization classification.

    Eligibility is established outside this immutable value, never by manual
    construction alone.
    """

    installation_id: int
    github_id: int
    login: str
    account_type: Literal["user", "organization"]

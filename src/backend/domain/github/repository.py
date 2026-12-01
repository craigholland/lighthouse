"""Represent observed GitHub repository metadata independently of transport/storage."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GithubRepository:
    """A temporary provider observation, without an independent Lighthouse record uid.

    Attributes:
        github_repository_id: Stable positive numeric provider identity.
        github_owner_id: Stable numeric repository-owner identity.
        name: Current repository name, usable as a Project-name default.
        full_name: Current owner/repository name, not a durable identity key.
        description: Current description; provider absence is normalized to empty text.
        private: Whether the provider classifies access as private.
        archived: Current archived state, used to exclude selection/registration.

    Construction does no validation or I/O. This observation is not permanent
    eligibility evidence; Save must obtain fresh authorized repository metadata.
    """

    github_repository_id: int
    github_owner_id: int
    name: str
    full_name: str
    description: str
    private: bool
    archived: bool

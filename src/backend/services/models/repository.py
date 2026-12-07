"""Own frozen repository-selection output with lossless external identity transport."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from src.backend.services.models.project import ProjectUpdate
from src.backend.domain.project import ProjectState


class RepositorySelection(BaseModel):
    """Current unarchived repository metadata and numeric-identity registration status.

    Native/Python IDs stay strict signed-64-bit integers. JSON uses canonical decimal
    strings so future browser consumers never round an unsafe JavaScript number.
    project_uid identifies an existing Project, not a new discovery-record identity.
    No authorization context or provider credentials are exposed by this output.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    github_repository_id: int = Field(strict=True, gt=0, le=2**63 - 1)
    github_owner_id: int = Field(strict=True, gt=0, le=2**63 - 1)
    name: str = Field(strict=True)
    full_name: str = Field(strict=True)
    description: str = Field(strict=True)
    private: bool = Field(strict=True)
    already_registered: bool
    project_uid: UUID | None
    # Native discovery offers reactivation; the staged HTTP contract stays unchanged.
    project_state: ProjectState | None = Field(default=None, exclude=True)

    @field_serializer("github_repository_id", "github_owner_id", when_used="json")
    def decimal_identity(self, value: int) -> str:
        """Serialize native external integers as exact canonical decimal JSON strings."""
        return str(value)


class ProjectRegistration(ProjectUpdate):
    """Request registration by selected local account and exact external repository ID.

    Names and descriptions use the existing Project descriptive validation. The
    repository full name is absent: current provider evidence supplies it at Save.
    This input contains neither an authorization snapshot nor credentials.
    """

    repo_account_uid: UUID
    github_repository_id: int = Field(strict=True, gt=0, le=2**63 - 1)

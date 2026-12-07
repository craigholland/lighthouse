"""Own validated Project service inputs and outputs, separate from native domain data.

Pydantic validation is local representation validation, not a GitHub lookup.
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.project import ProjectState


class ProjectUpdate(BaseModel):
    """Replace only Lighthouse-owned descriptive fields, never repository identity.

    Both strings are required and strict; name is trimmed/nonblank and description
    is preserved verbatim, including empty text. Frozen/extra-forbidding behavior
    rejects association fields rather than silently ignoring reassignment attempts.
    This is a full replacement, without partial-update or sentinel semantics.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(strict=True)
    description: str = Field(strict=True)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """Trim the supplied name and reject an empty or whitespace-only result.

        Returns:
            The normalized name, without speculative length restrictions.

        Raises:
            ValueError: The normalized name contains no text.
        """
        value = value.strip()
        if not value:
            raise ValueError(error_messages.NAME_MUST_CONTAIN_NON_WHITESPACE_TEXT)
        return value


class ProjectCreate(ProjectUpdate):
    """Validate all creation fields without establishing live repository eligibility.

    The registered owner's UUID and positive signed-64-bit repository ID identify
    the permanent association. Repository full name is trimmed GitHub metadata;
    user-owned name/description validation is shared with ProjectUpdate. Boolean,
    fractional and string-coerced numeric IDs are rejected without precision loss.
    """

    repo_account_uid: UUID
    github_repository_id: int = Field(strict=True, gt=0, le=2**63 - 1)
    github_repository: str = Field(strict=True)

    @field_validator("github_repository")
    @classmethod
    def validate_github_repository(cls, value: str) -> str:
        """Normalize a two-component owner/repository reference without network I/O.

        Returns:
            The trimmed reference with its supplied casing preserved.

        Raises:
            ValueError: Components are missing, contain whitespace, or use extra slashes.
        """
        value = value.strip()
        parts = value.split("/")
        if len(parts) != 2 or not all(parts) or any(char.isspace() for char in value):
            raise ValueError(error_messages.GITHUB_REPOSITORY_MUST_USE_OWNER_REPOSITORY_FORMAT)
        return value


class ProjectModel(ProjectCreate):
    """Represent all six Project fields, preserving both local and GitHub identities.

    Attribute-based validation accepts native Project objects. The ID is local
    identity, not a GitHub identifier; inherited strict input rules still apply.
    Repository IDs remain Python integers, including values above JavaScript's
    safe integer range; JSON alone uses canonical decimal strings.
    """

    model_config = ConfigDict(from_attributes=True)

    uid: UUID
    # Native lifecycle consumers retain state; existing HTTP metadata stays stable.
    state: ProjectState = Field(default=ProjectState.ACTIVE, exclude=True)

    @field_serializer("github_repository_id", when_used="json")
    def serialize_repository_id(self, value: int) -> str:
        """Preserve exact external identity across JSON and JavaScript boundaries."""
        return str(value)

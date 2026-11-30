"""Own validated Project service inputs and outputs, separate from native domain data.

Pydantic validation is local representation validation, not a GitHub lookup.
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProjectCreate(BaseModel):
    """Frozen, extra-forbidding input for complete Project creation/replacement.

    All three descriptive strings are required and reject null/coercion. Name and
    repository references are trimmed and checked; description is preserved even
    when empty. This is not a partial-update or sentinel-aware representation.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(strict=True)
    description: str = Field(strict=True)
    github_repository: str = Field(strict=True)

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
            raise ValueError("name must contain non-whitespace text")
        return value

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
            raise ValueError("github_repository must use owner/repository format")
        return value


class ProjectModel(ProjectCreate):
    """Frozen service output adding a required UUID to validated descriptive fields.

    Attribute-based validation accepts native Project objects. The ID is local
    identity, not a GitHub identifier; inherited strict input rules still apply.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID

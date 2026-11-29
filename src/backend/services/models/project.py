"""Validated input and output representations for Project use cases."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProjectCreate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(strict=True)
    description: str = Field(strict=True)
    github_repository: str = Field(strict=True)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must contain non-whitespace text")
        return value

    @field_validator("github_repository")
    @classmethod
    def validate_github_repository(cls, value: str) -> str:
        value = value.strip()
        parts = value.split("/")
        if len(parts) != 2 or not all(parts) or any(char.isspace() for char in value):
            raise ValueError("github_repository must use owner/repository format")
        return value


class ProjectModel(ProjectCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID

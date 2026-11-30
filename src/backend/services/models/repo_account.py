"""Validated local account metadata; no claim of GitHub verification."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RepoAccountCreate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    github_id: int = Field(strict=True, gt=0)
    login: str = Field(strict=True)
    account_type: Literal["user", "organization"]
    label: str = Field(default="", strict=True)

    @field_validator("login", "label")
    @classmethod
    def trim_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("login")
    @classmethod
    def nonblank_login(cls, value: str) -> str:
        if not value:
            raise ValueError("login must contain non-whitespace text")
        return value


class RepoAccountModel(RepoAccountCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID

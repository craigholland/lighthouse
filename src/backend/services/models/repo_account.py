"""Own validated Repo Account metadata I/O; no model establishes provider access."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.backend.domain.errors import messages as error_messages


class RepoAccountCreate(BaseModel):
    """Frozen metadata input for an individual or organization repository owner.

    GitHub ID must be a strict positive integer; login/type are required, and label
    defaults empty. Extra fields, nulls and non-string login/label values fail.
    Login/label are trimmed. Verification is registration policy, not validation
    performed by this model, and the authorizing user may be a different person.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    github_id: int = Field(strict=True, gt=0)
    login: str = Field(strict=True)
    account_type: Literal["user", "organization"]
    label: str = Field(default="", strict=True)

    @field_validator("login", "label")
    @classmethod
    def trim_text(cls, value: str) -> str:
        """Normalize surrounding login/label whitespace while preserving internal text."""
        return value.strip()

    @field_validator("login")
    @classmethod
    def nonblank_login(cls, value: str) -> str:
        """Reject an empty normalized login without discovering or verifying an account.

        Raises:
            ValueError: The supplied login contains no non-whitespace text.
        """
        if not value:
            raise ValueError(error_messages.LOGIN_MUST_CONTAIN_NON_WHITESPACE_TEXT)
        return value


class RepoAccountModel(RepoAccountCreate):
    """Frozen account metadata output with a required local UUID.

    Attribute-based validation accepts RepoAccount domain records. Neither the
    local UUID nor the stable numeric GitHub ID establishes live authorization.
    """

    model_config = ConfigDict(from_attributes=True)

    uid: UUID

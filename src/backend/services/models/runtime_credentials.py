"""Represent safe summaries and the native-only, one-use secret transfer boundary."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, SecretBytes, SecretStr

from src.backend.domain.runtime_credential import PossessionState


class CredentialSummary(BaseModel):
    """Owner-visible metadata; issuance/save state is separate from Node proof."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    runtime_uid: UUID
    credential_uid: UUID | None
    created_datetime: datetime | None
    saved_datetime: datetime | None
    possession: PossessionState


class CredentialIssue(BaseModel):
    """Native Rust-only response; never forward its bearer handle to the WebView."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    summary: CredentialSummary
    download_handle: SecretStr
    expires_datetime: datetime


class CredentialRedemption(BaseModel):
    """Native-only request bound to a Runtime and its newly issued credential."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    runtime_uid: UUID
    credential_uid: UUID
    download_handle: SecretStr


class CredentialDownload(BaseModel):
    """Native-only bytes for one protected file save, never an ordinary UI result."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    runtime_uid: UUID
    credential_uid: UUID
    filename: str
    private_key_pem: SecretBytes

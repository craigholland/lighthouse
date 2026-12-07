"""Validate communication inputs and role-safe conversation projections."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.backend.domain.communication import HandoffOutcome, JournalEntry, ReceiptMilestone
from src.backend.domain.message import Envelope, Participant
from src.backend.domain.project_role import ProjectRole


MAX_CONTENT_CHARACTERS = 16_384
MAX_HISTORY_MESSAGES = 100
MAX_REQUEST_BYTES = 256 * 1024
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
RPC_TIMEOUT_SECONDS = 20


class MessageDraft(BaseModel):
    """Prepare stable identity/time with sender derived from authenticated authority."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    project_uid: UUID
    recipient: Participant
    content: str = Field(strict=True, min_length=1, max_length=MAX_CONTENT_CHARACTERS)
    reply_to_uid: UUID | None = None


class ReceiptInput(BaseModel):
    """Supply evidence for an exact historical attempt, never a claimed Runtime UID."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    message_uid: UUID
    correlation_uid: UUID
    milestone: ReceiptMilestone


class HandoffReport(BaseModel):
    """Integration evidence about its exact current offer, not model-written text.

    The counter rejects stale negative reports after a retry with the same
    correlation. Positive late acknowledgements retain their existing contract.
    Node derives Runtime identity and time; no raw host exception is accepted.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")
    message_uid: UUID
    correlation_uid: UUID
    offer_count: int = Field(ge=1)
    outcome: HandoffOutcome


class ConversationView(BaseModel):
    """Role-safe values, without internal submission/attempt attribution."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    project_uid: UUID
    messages: tuple[Envelope, ...]


class RuntimeProjectView(BaseModel):
    """Expose own occupancy and configurable role definitions without other identities."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    project_uid: UUID
    own_role_uid: UUID
    roles: tuple[ProjectRole, ...]


class OwnerConversationChanges(BaseModel):
    """Owner-only latest-record upserts with internal attribution and resume state."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    project_uid: UUID
    entries: tuple[JournalEntry, ...]
    next_cursor: str
    has_more: bool


class RuntimeConversationChanges(BaseModel):
    """Current-role upserts; the opaque query cursor conveys no authority."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    project_uid: UUID
    messages: tuple[Envelope, ...]
    next_cursor: str
    has_more: bool

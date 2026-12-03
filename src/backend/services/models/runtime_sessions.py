"""Validate Session wire commands and expose only public server proposal data."""

import base64
from datetime import datetime
import re
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from src.backend.domain.runtime_operation import RuntimeOperationOutcome, RuntimeProofPurpose
from src.backend.domain.runtime_session import RuntimeBinding, RuntimeFence, RuntimeSession, SessionProposal


def canonical_v4(value: object) -> UUID:
    """Parse only exact RFC UUIDv4 identities, not alternate wire spellings."""
    if isinstance(value, UUID):
        uid = value
    elif isinstance(value, str):
        uid = UUID(value)
        if str(uid) != value:
            raise ValueError("Invalid Runtime identity")
    else:
        raise ValueError("Invalid Runtime identity")
    if uid.version != 4:
        raise ValueError("Invalid Runtime identity")
    return uid


def decode_256(value: object) -> bytes:
    """Parse a canonical 256-bit unpadded base64url token without echoing its value."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", value):
        raise ValueError("Invalid Runtime token")
    binary = base64.urlsafe_b64decode(value + "=")
    if len(binary) != 32 or encode_256(binary) != value:
        raise ValueError("Invalid Runtime token")
    return binary


def encode_256(value: bytes) -> str:
    """Encode 256-bit protocol fields canonically without padding."""
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


Uid = Annotated[UUID, BeforeValidator(canonical_v4)]
Epoch = Annotated[int, Field(strict=True, ge=1, le=2**63-1)]
Counter = Annotated[int, Field(strict=True, ge=0, le=2**63-1)]


class ProtocolModel(BaseModel):
    """Reject unknown data and never embed invalid caller fields in error strings."""

    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always",
                              hide_input_in_errors=True, from_attributes=True)


class SessionBindingInput(ProtocolModel):
    """Bind the request to one installation and exact public Runtime identities."""

    runtime_uid: Uid
    authentication_key_uid: Uid
    machine_uid: Uid
    machine_certificate_uid: Uid
    association_uid: Uid
    authority_epoch: Epoch
    audience: Annotated[str, Field(strict=True, min_length=1, max_length=96)]

    integration_uid: Uid | None = Field(default=None, exclude_if=lambda value: value is None)

    def native_binding(self) -> RuntimeBinding:
        """Convert the public identity fields into the repository's native tuple."""
        return RuntimeBinding(self.runtime_uid, self.authentication_key_uid, self.machine_uid,
                              self.machine_certificate_uid, self.association_uid)


class FenceView(ProtocolModel):
    """Carry both counter components exactly as integer tokens."""

    authority_epoch: Epoch
    counter: Counter

    def native_fence(self) -> RuntimeFence:
        """Return the corresponding runtime-owned fence value."""
        return RuntimeFence(self.authority_epoch, self.counter)


class SessionProposalView(ProtocolModel):
    """Require the explicit nullable slot identity and its observed lease deadline."""

    expected_session_uid: Uid | None
    expected_session_lease_expires_at: AwareDatetime | None
    expected_fence: FenceView
    proposed_session_uid: Uid
    proposed_fence: FenceView

    def native_proposal(self) -> SessionProposal:
        """Retain the exact observations and preallocated Session ID for comparison."""
        return SessionProposal(self.expected_session_uid, self.expected_session_lease_expires_at,
                               self.expected_fence.native_fence(), self.proposed_session_uid,
                               self.proposed_fence.native_fence())


class SessionChallengeInput(SessionBindingInput):
    """Request a bounded proposal or follow-up proof, never an execution lease."""

    purpose: RuntimeProofPurpose
    operation_uid: Uid
    execution_verifier: Annotated[str, Field(strict=True, min_length=43, max_length=43, repr=False)]
    session_uid: Uid | None = None

    @model_validator(mode="after")
    def only_supported_shape(self) -> Self:
        """Require the original verifier and explicit expected old slot where applicable."""
        decode_256(self.execution_verifier)
        if (self.purpose not in (RuntimeProofPurpose.SESSION_CREATE,
                                 RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL,
                                 RuntimeProofPurpose.SESSION_REPLACE,
                                 RuntimeProofPurpose.OPERATION_RECOVERY,
                                 RuntimeProofPurpose.SESSION_INSPECT)
                or (self.purpose in (RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL,
                                     RuntimeProofPurpose.SESSION_REPLACE, RuntimeProofPurpose.SESSION_INSPECT))
                != (self.session_uid is not None)):
            raise ValueError("Invalid Session challenge request")
        return self


class SessionChallengeView(ProtocolModel):
    """Server-supplied proof inputs with public original/expected/proposed context."""

    challenge_uid: Uid
    nonce: str = Field(repr=False)
    issued_at: int
    expires_at: int
    purpose: RuntimeProofPurpose
    operation_uid: Uid
    runtime_uid: Uid
    authentication_key_uid: Uid
    machine_certificate_uid: Uid
    association_uid: Uid
    audience: str
    expected_session_uid: Uid | None = None
    expected_session_lease_expires_at: datetime | None = None
    expected_fence: FenceView | None = None
    proposed_session_uid: Uid | None = None
    proposed_fence: FenceView | None = None
    result_session_uid: Uid | None = None
    result_fence: FenceView | None = None
    result_lease_expires_at: datetime | None = None
    current_fence: FenceView
    integration_uid: Uid | None = Field(default=None, exclude_if=lambda value: value is None)


class SignedSessionInput(SessionBindingInput):
    """Identify the durable proof and operation; the digest covers these raw bytes."""

    purpose: RuntimeProofPurpose
    operation_uid: Uid
    challenge_uid: Uid
    mode: Literal["create", "prepare-replacement", "replace"] | None = None
    proposal: SessionProposalView | None = None
    session_uid: Uid | None = None
    session_fence: FenceView | None = None


    @model_validator(mode="after")
    def exact_mode(self) -> Self:
        """Bind the signed mode to the independently issued challenge purpose."""
        expected = {
            RuntimeProofPurpose.SESSION_CREATE: "create",
            RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL: "prepare-replacement",
            RuntimeProofPurpose.SESSION_REPLACE: "replace",
        }.get(self.purpose)
        if self.mode != expected:
            raise ValueError("Invalid Session operation mode")
        return self


class RuntimeSessionView(ProtocolModel):
    """Expose the original descriptor without returning reusable execution material."""

    uid: Uid
    operation_uid: Uid
    runtime_uid: Uid
    authentication_key_uid: Uid
    machine_uid: Uid
    machine_certificate_uid: Uid
    association_uid: Uid
    fence: FenceView
    created_at: AwareDatetime
    lease_expires_at: AwareDatetime
    integration_uid: Uid | None = Field(default=None, exclude_if=lambda value: value is None)

    @classmethod
    def from_native(cls, source: RuntimeSession) -> Self:
        """Translate and validate the result while the transaction can still roll back."""
        binding = source.binding
        return cls(uid=source.uid, operation_uid=source.operation_uid, runtime_uid=binding.runtime_uid,
                   authentication_key_uid=binding.authentication_key_uid, machine_uid=binding.machine_uid,
                   machine_certificate_uid=binding.machine_certificate_uid, association_uid=binding.association_uid,
                   fence=FenceView.model_validate(source.fence), created_at=source.created_at,
                   lease_expires_at=source.lease_expires_at, integration_uid=source.integration_uid)


class RuntimeSessionCurrentView(ProtocolModel):
    """Keep the renewable current lease independent of the original Session receipt."""

    lease_expires_at: AwareDatetime
    heartbeat_sequence: Counter
    closed_intent_number: Counter

    @model_validator(mode="after")
    def valid_watermark(self) -> Self:
        """An accepted heartbeat also closes an intent; closure alone is not a renewal."""
        if self.closed_intent_number < self.heartbeat_sequence:
            raise ValueError("Invalid current Session watermark")
        return self


class SessionDecisionView(ProtocolModel):
    """Distinguish immutable historical outcome from current usability."""

    outcome: RuntimeOperationOutcome | None
    session: RuntimeSessionView | None = None
    historical: bool = Field(default=False, exclude_if=lambda value: not value)
    current: bool = False
    current_presence: RuntimeSessionCurrentView | None = Field(default=None, exclude_if=lambda value: value is None)
    proposal_operation_uid: Uid | None = None
    proposal: SessionProposalView | None = None

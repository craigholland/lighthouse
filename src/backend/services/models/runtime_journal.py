"""Encode the exact protected journal shape without writing plaintext to disk."""

import base64
from hashlib import sha256
import json
from typing import Annotated, Any, Literal, Self

from pydantic import AwareDatetime, BeforeValidator, ConfigDict, Field, model_validator

from src.backend.domain.errors.runtime_client import RuntimeJournalHeldError
from src.backend.domain.runtime_client_attempt import (
    HeartbeatAttemptPhase, OriginalExecution, PresenceAttempt, RuntimeAttemptPhase,
    RuntimeExecutionAttempt, RuntimeJournalBinding, RuntimeJournalState,
)
from src.backend.domain.runtime_enrollment import EnrollmentTarget
from src.backend.domain.runtime_presence import PresenceIntent
from src.backend.domain.runtime_session import RuntimeBinding, SessionMode
from src.backend.services.models.runtime_sessions import Counter, Epoch, ProtocolModel, SessionProposalView, Uid

_MAX_RECORD = 96 * 1024


def _unique_keys(entries: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject repeated fields before model validation can collapse them."""
    result = {}
    for key, value in entries:
        if key in result:
            raise ValueError("Duplicate journal field")
        result[key] = value
    return result


def _bytes(value: object) -> bytes:
    """Accept native bytes or exactly the wire encoding produced by the protected codec."""
    if type(value) is bytes:
        return value
    if not isinstance(value, str) or len(value) > _MAX_RECORD:
        raise ValueError("Invalid encoded journal field")
    raw = base64.b64decode(value, altchars=b"-_", validate=True)
    if base64.urlsafe_b64encode(raw).decode("ascii") != value:
        raise ValueError("Noncanonical encoded journal field")
    return raw


class _JournalModel(ProtocolModel):
    """Keep validated binary values out of diagnostic strings and encode as base64."""

    model_config = ConfigDict(ser_json_bytes="base64")


class _PublicTuple(_JournalModel):
    """Store exactly the durable Runtime registration links."""

    runtime_uid: Uid
    authentication_key_uid: Uid | None = None
    machine_uid: Uid
    machine_certificate_uid: Uid
    association_uid: Uid | None


class _Binding(_JournalModel):
    """Bind a journal to an exact installation, epoch, and public authority tuple."""

    installation_uid: Uid
    authority_epoch: Epoch
    audience: Annotated[str, Field(strict=True, min_length=1, max_length=96)]
    binding: _PublicTuple
    integration_uid: Uid | None
    runtime_key_fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None

    def native(self) -> RuntimeJournalBinding:
        """Return validated public scope with no private paths or OS handles."""
        raw = self.binding.model_dump()
        if raw["authentication_key_uid"] is None:
            if self.runtime_key_fingerprint is None:
                raise ValueError("Missing enrollment key fingerprint")
            raw.pop("authentication_key_uid")
            identity = EnrollmentTarget(**raw)
        else:
            identity = RuntimeBinding(**raw)
        return RuntimeJournalBinding(self.installation_uid, self.authority_epoch, self.audience,
                                     identity, self.integration_uid, self.runtime_key_fingerprint)


class _Execution(_JournalModel):
    """Keep the original secret and exact checked proposal of one execution attempt."""

    uid: Uid
    mode: SessionMode
    execution_secret: Annotated[bytes, BeforeValidator(_bytes), Field(repr=False, min_length=32, max_length=32)]
    proposal: SessionProposalView | None

    def native(self) -> RuntimeExecutionAttempt:
        """Materialize one protected attempt only after validating its wire shape."""
        return RuntimeExecutionAttempt(self.uid, self.mode, self.execution_secret,
                                       None if self.proposal is None else self.proposal.native_proposal())


class _Original(_JournalModel):
    """Retain the original immutable descriptor separately from current lease evidence."""

    session_uid: Uid
    operation_uid: Uid
    authority_epoch: Epoch
    fence_counter: Epoch
    created_at: AwareDatetime
    original_lease_expires_at: AwareDatetime


class _Intent(_JournalModel):
    """Reconstitute a native transient intent from exact counters, not UUID aliases."""

    session_uid: Uid
    number: Epoch
    recovery_number: Epoch | None


class _Pulse(_JournalModel):
    """Retain frozen exact issuance/observation bytes and optional proved descriptor."""

    intent: _Intent
    phase: HeartbeatAttemptPhase
    expected_sequence: Counter
    observation_sample_uid: Uid
    issuance_fingerprint: Annotated[str, Field(strict=True, pattern=r"^[a-f0-9]{64}$")]
    issuance_body: Annotated[bytes, BeforeValidator(_bytes), Field(repr=False, min_length=1, max_length=16 * 1024)]
    observation_body: Annotated[bytes, BeforeValidator(_bytes), Field(repr=False, min_length=1, max_length=4 * 1024)]
    challenge_uid: Uid | None
    nonce: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")] | None = Field(repr=False)
    signature_issued_at: Counter | None
    signature_expires_at: Counter | None

    @model_validator(mode="after")
    def exact_descriptor(self) -> Self:
        """Never allow partly known proof metadata or an inverted proof interval."""
        present = tuple(value is not None for value in
                        (self.challenge_uid, self.nonce, self.signature_issued_at, self.signature_expires_at))
        if any(present) and not all(present):
            raise ValueError("Partial journal proof descriptor")
        if (self.signature_issued_at is not None and self.signature_expires_at is not None
                and self.signature_expires_at <= self.signature_issued_at):
            raise ValueError("Invalid journal proof interval")
        if self.phase in (HeartbeatAttemptPhase.DESCRIPTOR_KNOWN, HeartbeatAttemptPhase.MUTATION_UNCERTAIN):
            if not all(present):
                raise ValueError("Missing journal proof descriptor")
        return self

    def native(self) -> PresenceAttempt:
        """Preserve exact uncertain intent and original signed bytes separately."""
        return PresenceAttempt(PresenceIntent(**self.intent.model_dump()), self.phase, self.expected_sequence,
                               self.observation_sample_uid, self.issuance_fingerprint, self.issuance_body,
                               self.observation_body, self.challenge_uid, self.nonce,
                               self.signature_issued_at, self.signature_expires_at)


class _Record(_JournalModel):
    """Define the versioned protected record, independent of the storage mechanism."""

    version: Literal[1]
    revision: Epoch
    binding: _Binding
    phase: RuntimeAttemptPhase
    enrollment_operation_uid: Uid | None
    confirmed_execution: _Execution | None
    pending_execution: _Execution | None
    original: _Original | None
    current_lease_expires_at: AwareDatetime | None
    heartbeat_sequence: Counter
    last_closed_intent_number: Counter
    pending_heartbeat: _Pulse | None
    enrollment_key_uid: Uid | None = None

    @model_validator(mode="after")
    def exact_state(self) -> Self:
        """Reject inconsistent receipts and uncertain current pulse identities."""
        if (self.confirmed_execution is None) != (self.original is None):
            raise ValueError("Inconsistent journal execution")
        if self.original is not None and self.confirmed_execution is not None:
            if (self.confirmed_execution.uid != self.original.operation_uid or
                    self.original.authority_epoch != self.binding.authority_epoch or
                    self.original.original_lease_expires_at <= self.original.created_at):
                raise ValueError("Inconsistent journal receipt")
        if self.phase is RuntimeAttemptPhase.SESSION_CONFIRMED and self.original is None:
            raise ValueError("Missing confirmed journal execution")
        if self.pending_heartbeat is not None and (
            self.original is None or self.pending_heartbeat.intent.session_uid != self.original.session_uid
        ):
            raise ValueError("Inconsistent journal heartbeat")
        if self.last_closed_intent_number < self.heartbeat_sequence:
            raise ValueError("Inconsistent journal counters")
        return self

    def native(self) -> RuntimeJournalState:
        """Return a framework-free protected state snapshot for client recovery."""
        return RuntimeJournalState(
            self.version, self.revision, self.binding.native(), self.phase, self.enrollment_operation_uid,
            None if self.confirmed_execution is None else self.confirmed_execution.native(),
            None if self.pending_execution is None else self.pending_execution.native(),
            None if self.original is None else OriginalExecution(**self.original.model_dump()),
            self.current_lease_expires_at, self.heartbeat_sequence, self.last_closed_intent_number,
            None if self.pending_heartbeat is None else self.pending_heartbeat.native(),
            self.enrollment_key_uid,
        )


def binding_entropy(binding: RuntimeJournalBinding) -> bytes:
    """Derive DPAPI additional entropy from the exact nonsecret protected binding."""
    try:
        bound = _Binding.model_validate(binding)
        if bound.native() != binding:
            raise ValueError("Invalid stable journal identity")
        fields = bound.model_dump(mode="json", exclude_none=True)
        encoded = json.dumps(fields, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
        return sha256(b"lighthouse-runtime-journal-v1\0" + encoded).digest()
    except (ValueError, TypeError):
        raise RuntimeJournalHeldError("Invalid Runtime journal binding") from None


def encode_journal(state: RuntimeJournalState, binding: RuntimeJournalBinding) -> bytes:
    """Validate a native save before returning bytes to protected custody only."""
    try:
        if state.binding != binding:
            raise ValueError
        encoded = _Record.model_validate(state).model_dump_json().encode("utf-8")
        if not 1 <= len(encoded) <= _MAX_RECORD:
            raise ValueError
        return encoded
    except (ValueError, TypeError):
        raise RuntimeJournalHeldError("Invalid Runtime journal state") from None


def decode_journal(data: bytes, binding: RuntimeJournalBinding) -> RuntimeJournalState:
    """Fail closed on wrong binding, unknown version, duplicate fields, or corrupt data."""
    try:
        if type(data) is not bytes or not 1 <= len(data) <= _MAX_RECORD:
            raise ValueError
        raw = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys)
        if not isinstance(raw, dict) or type(raw.get("version")) is not int:
            raise ValueError
        state = _Record.model_validate(raw).native()
        if state.binding != binding:
            raise ValueError
        return state
    except (ValueError, TypeError, RecursionError):
        raise RuntimeJournalHeldError("Invalid protected Runtime journal") from None

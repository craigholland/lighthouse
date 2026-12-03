"""Validate the strict typed input to a presence challenge."""

from datetime import timedelta
from hashlib import sha256
import json
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from src.backend.domain.runtime_presence import (
    ConnectorHealth, ContextAvailability, OBSERVATION_FRESHNESS, ObservationSource, OperationalState, PresenceIntent,
)
from src.backend.domain.runtime_presence_issuance import PresenceIssuanceStatus
from src.backend.services.models.runtime_sessions import (
    Counter,
    Epoch,
    FenceView,
    ProtocolModel,
    SessionBindingInput,
    Uid,
    decode_256,
)

TransientUid = Annotated[str, Field(strict=True, min_length=36, max_length=36)]
Verifier = Annotated[str, Field(strict=True, min_length=43, max_length=43, repr=False)]


class _PresenceCorrelationInput(SessionBindingInput):
    """Require exact authority, intent, sequence, and explicit recovery fields.

    Validation checks the typed shape and internal agreement, not database
    authority. The API decoder must separately reject duplicate JSON keys.
    """

    purpose: Literal["heartbeat", "heartbeat_recovery"]
    installation_uid: Uid
    integration_uid: Uid
    operation_uid: Uid
    session_uid: Uid
    session_fence: FenceView
    execution_verifier: Verifier
    intent_number: Epoch
    intent_uid: TransientUid
    expected_sequence: Counter
    proposed_sequence: Epoch
    recovery_number: Epoch | None
    recovery_uid: TransientUid | None

    @model_validator(mode="after")
    def validate_echo(self) -> Self:
        """Check exact derivations, strict verifier form and fence/sequence agreement."""
        decode_256(self.execution_verifier)
        if self.session_fence.authority_epoch != self.authority_epoch or self.session_fence.counter < 1:
            raise ValueError("Invalid current Session fence")
        if self.proposed_sequence != self.expected_sequence + 1:
            raise ValueError("Invalid heartbeat sequence")
        intent = self.native_intent()
        if self.intent_uid != str(intent.uid):
            raise ValueError("Invalid heartbeat intent identity")
        if self.purpose == "heartbeat":
            if self.recovery_number is not None or self.recovery_uid is not None:
                raise ValueError("Unexpected recovery identity")
        elif intent.recovery_uid is None or self.recovery_uid != str(intent.recovery_uid):
            raise ValueError("Invalid heartbeat recovery identity")
        return self

    def native_intent(self) -> PresenceIntent:
        """Return the transient native intent without credential information."""
        return PresenceIntent(self.session_uid, self.intent_number, self.recovery_number)

class PresenceIssuanceInput(_PresenceCorrelationInput):
    """Admit the envelope sample identity only on regular issuance and recovery."""

    sample_uid: Uid

    def fingerprint(self, *, parent: bool = False) -> str:
        """Hash the approved typed array, optionally identifying the original parent.

        This is idempotency identification, not signature authentication.
        """
        purpose = "heartbeat" if parent else self.purpose
        recovery_number = None if parent else self.recovery_number
        recovery_uid = None if parent else self.recovery_uid
        ordered: tuple[str | int | None, ...] = (
            "lighthouse-presence-issuance-v1", purpose, str(self.installation_uid),
            self.authority_epoch, self.audience, str(self.runtime_uid), str(self.authentication_key_uid),
            str(self.machine_uid), str(self.machine_certificate_uid), str(self.association_uid),
            str(self.integration_uid), str(self.operation_uid), str(self.session_uid),
            self.session_fence.authority_epoch, self.session_fence.counter, self.execution_verifier,
            self.intent_number, self.intent_uid, self.expected_sequence, self.proposed_sequence,
            str(self.sample_uid), recovery_number, recovery_uid,
        )
        canonical = json.dumps(ordered, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        return sha256(canonical.encode("ascii")).hexdigest()


class PresenceChallengeView(PresenceIssuanceInput):
    """Echo one original descriptor; terminal results never disclose nonce material."""

    status: PresenceIssuanceStatus
    request_fingerprint: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    challenge_uid: Uid | None
    nonce: Annotated[str, Field(strict=True, min_length=43, max_length=43)] | None = Field(repr=False)
    issued_at: Counter | None
    expires_at: Counter | None


class ObservationDiagnostic(StrEnum):
    """Finite adapter-facing labels; no public raw diagnostics or tracebacks."""

    CONTEXT_ABSENT = "context_absent"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    OBSERVATION_TIMED_OUT = "observation_timed_out"
    SCHEMA_MISMATCH = "schema_mismatch"
    UNSUPPORTED_PAUSE = "unsupported_pause"
    GENERATION_UNCONFIRMED = "generation_unconfirmed"
    WAITING_ON_APPROVAL = "waiting_on_approval"
    WAITING_ON_USER_INPUT = "waiting_on_user_input"
    WAITING_ON_APPROVAL_AND_INPUT = "waiting_on_approval_and_input"


BoundedName = Annotated[str, Field(strict=True, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$")]
PublicDigest = Annotated[str, Field(strict=True, pattern=r"^[a-f0-9]{64}$")]


class ObservationInference(ProtocolModel):
    """Attribute bounded inference without accepting a raw evidence payload."""

    method: BoundedName
    version: BoundedName
    evidence_digest: PublicDigest


class ObservationDimension[T: StrEnum](ProtocolModel):
    """Carry separately measured age and provenance for one typed dimension."""

    sample_uid: Uid
    sequence: Epoch
    age_ms: Counter
    value: T
    source: ObservationSource
    inference: ObservationInference | None
    diagnostic_code: ObservationDiagnostic | None

    @model_validator(mode="after")
    def exact_source(self) -> Self:
        """Require an inference method only for inferred observations."""
        if (self.source is ObservationSource.ADAPTER_INFERRED) != (self.inference is not None):
            raise ValueError("Observation provenance does not match its source")
        return self


class ObservedCapabilityProposal(ProtocolModel):
    """Describe one unpublished bounded claim; the Connector cannot adopt it as authority."""

    kind: Literal["integration", "agent"]
    name: BoundedName
    source: Literal["adapter", "agent"]
    version: BoundedName
    digest: PublicDigest


class ObservedTechnicalReport(ObservedCapabilityProposal):
    """Observe a finite support outcome, not independent verification or Owner acceptance."""

    outcome: Literal["supported", "unsupported", "failed", "inconclusive"]


class PresenceObservation(ProtocolModel):
    """Carry the initial B1 observation profile, with actual context incarnation unknown."""

    sample_uid: Uid
    sequence: Epoch
    context_generation_uid: None
    context_generation_source: Literal["unknown"]
    observer_generation_uid: Uid
    connector_health: ObservationDimension[ConnectorHealth]
    context_availability: ObservationDimension[ContextAvailability]
    operational_state: ObservationDimension[OperationalState]
    adapter_version: BoundedName
    environment_fingerprint: PublicDigest
    manifest_revision_uid: Uid | None
    capability_proposals: Annotated[tuple[ObservedCapabilityProposal, ...], Field(max_length=8)]
    technical_reports: Annotated[tuple[ObservedTechnicalReport, ...], Field(max_length=8)]

    def with_elapsed_age(self, elapsed_ms: int | None) -> Self:
        """Increase each existing age without changing the frozen sample or provenance.

        None means the journal does not provide a trustworthy elapsed interval;
        all dimensions then reach at least the freshness ceiling.
        """
        ceiling = OBSERVATION_FRESHNESS // timedelta(milliseconds=1)
        changes = {}
        for name in ("connector_health", "context_availability", "operational_state"):
            dimension = getattr(self, name)
            age = ceiling if elapsed_ms is None else min(ceiling, dimension.age_ms + elapsed_ms)
            changes[name] = dimension.model_copy(update={"age_ms": max(dimension.age_ms, age)})
        return type(self).model_validate(self.model_dump() | changes)

    @model_validator(mode="after")
    def bounded_public_observation(self) -> Self:
        """Reject overlarge envelopes, duplicate claim names and reused sample namespaces."""
        samples = {self.sample_uid, self.connector_health.sample_uid, self.context_availability.sample_uid,
                   self.operational_state.sample_uid}
        proposals = self.capability_proposals
        reports = self.technical_reports
        if len(samples) != 4 or len(proposals) + len(reports) > 8:
            raise ValueError("Invalid presence observation bounds")
        if len({(item.kind, item.name) for item in proposals}) != len(proposals):
            raise ValueError("Duplicate presence capability proposal")
        if len({(item.kind, item.name) for item in reports}) != len(reports):
            raise ValueError("Duplicate presence technical report")
        if len(self.model_dump_json().encode("utf-8")) > 4 * 1024:
            raise ValueError("Presence observation exceeds the wire limit")
        return self


class SignedPresenceHeartbeat(_PresenceCorrelationInput):
    """Sign the exact heartbeat echo, whose only envelope sample is nested."""

    purpose: Literal["heartbeat"]
    challenge_uid: Uid
    observation: PresenceObservation

    def issuance(self) -> PresenceIssuanceInput:
        """Compute the original typed A1 issuance input from the signed request."""
        return PresenceIssuanceInput(**self.model_dump(exclude={"challenge_uid", "observation"}),
                                     sample_uid=self.observation.sample_uid)


class SignedPresenceRecovery(PresenceIssuanceInput):
    """Sign a recovery child without accepting new observations."""

    purpose: Literal["heartbeat_recovery"]
    challenge_uid: Uid

    def issuance(self) -> PresenceIssuanceInput:
        """Return the exact child issuance input with only the proof reference removed."""
        return PresenceIssuanceInput.model_validate(self.model_dump(exclude={"challenge_uid"}))


class HeartbeatClientReceipt(SessionBindingInput):
    """Validate a full public wire receipt without accepting any proof material."""

    installation_uid: Uid
    integration_uid: Uid
    operation_uid: Uid
    session_uid: Uid
    session_fence: FenceView
    intent_uid: Uid | str
    intent_number: Epoch
    sequence: Epoch
    sample_uid: Uid
    accepted_at: AwareDatetime
    current_lease_expires_at: AwareDatetime
    request_fingerprint: PublicDigest
    participation_mode: str
    participation_version: Counter


class HeartbeatClientRecovery(ProtocolModel):
    """Represent a signed reconciliation that cannot by itself renew a deadline."""

    outcome: str
    closed_intent_number: Epoch
    receipt: HeartbeatClientReceipt | None

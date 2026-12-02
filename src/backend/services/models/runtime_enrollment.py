"""Validate bounded Machine observations and initial Runtime enrollment messages."""

import base64
from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from src.backend.domain.machine_certificate import MachineCertificate, MachineCertificateState
from src.backend.domain.runtime_enrollment import EnrollmentTarget, RuntimeKeyState
from src.backend.domain.runtime_key_transition import (
    RuntimeKeyTransition, SourceKeyState, TransitionKind, TransitionSource, TransitionState,
)
from src.backend.domain.runtime_operation import RuntimeOperationOutcome, RuntimeProofPurpose
from src.backend.services.models.runtime_sessions import Epoch, ProtocolModel, Uid, decode_256

Fingerprint = Annotated[str,Field(strict=True,pattern=r"^[a-f0-9]{64}$")]


class EnrollmentBindingInput(ProtocolModel):
    """Name a current enrollment association or a transition's source observation."""

    runtime_uid: Uid
    machine_uid: Uid
    machine_certificate_uid: Uid
    association_uid: Uid | None
    transition_uid: Uid | None = Field(default=None, exclude_if=lambda value: value is None)

    def native_target(self) -> EnrollmentTarget:
        """Translate the public exact identities into a native target."""
        return EnrollmentTarget(self.runtime_uid,self.machine_uid,self.machine_certificate_uid,self.association_uid)


class EnrollmentTargetInput(EnrollmentBindingInput):
    """Initial Owner enrollment must name a current association and no transition."""

    association_uid: Uid
    transition_uid: None = Field(default=None, exclude=True)


class EnrollmentCredentialView(EnrollmentBindingInput):
    """Write-only response to the trusted native broker; never return from a read."""

    uid: Uid
    expires_at: datetime
    credential: str = Field(repr=False)


class EnrollmentSubmission(EnrollmentBindingInput):
    """Carry the one-use authorization and candidate public key over Machine TLS."""

    operation_uid: Uid
    authorization_uid: Uid
    authority_epoch: Epoch
    audience: Annotated[str,Field(strict=True,min_length=1,max_length=96)]
    credential: Annotated[str,Field(strict=True,min_length=43,max_length=43,repr=False)]
    public_spki: Annotated[str,Field(strict=True,min_length=124,max_length=124)]

    @model_validator(mode="after")
    def single_encoding(self) -> Self:
        """Reject alternate encodings and private-key payloads before admission."""
        decode_256(self.credential)
        self.spki_bytes()
        return self

    def spki_bytes(self) -> bytes:
        """Decode one fixed-size canonical base64 P-256 SPKI candidate."""
        raw = base64.b64decode(self.public_spki,validate=True)
        if len(raw)!=91 or base64.b64encode(raw).decode()!=self.public_spki:
            raise ValueError("Invalid Runtime public key")
        return raw


class EnrollmentProofInput(EnrollmentBindingInput):
    """Use the original operation and public fingerprint before knowing a key UID."""

    purpose: Literal[RuntimeProofPurpose.ENROLLMENT_COMPLETE, RuntimeProofPurpose.TRANSITION_PROOF, RuntimeProofPurpose.OPERATION_RECOVERY]
    operation_uid: Uid
    fingerprint: Fingerprint
    authority_epoch: Epoch
    audience: Annotated[str,Field(strict=True,min_length=1,max_length=96)]


class SignedEnrollmentInput(EnrollmentProofInput):
    """Bind exact proof consumption to the challenge UID and raw signed bytes."""

    challenge_uid: Uid


class EnrollmentChallengeView(EnrollmentProofInput):
    """Return one fresh retained challenge without granting participation."""

    challenge_uid: Uid
    nonce: str = Field(repr=False)
    issued_at: int
    expires_at: int


class EnrollmentResultView(EnrollmentBindingInput):
    """Return non-secret candidate identity and its original outcome."""

    operation_uid: Uid
    authentication_key_uid: Uid
    fingerprint: Fingerprint
    state: RuntimeKeyState
    outcome: RuntimeOperationOutcome | None
    transition_state: TransitionState | None = Field(default=None, exclude_if=lambda value: value is None)


class CertificateProbe(ProtocolModel):
    """Ask the trusted listener to observe a pending TLS certificate."""

    purpose: Literal["certificate_probe"]
    machine_certificate_uid: Uid


class MachineCertificateView(ProtocolModel):
    """Public leaf status distinguishes observation from application activation."""

    uid: Uid
    machine_uid: Uid
    fingerprint: Fingerprint
    state: MachineCertificateState
    observed_at: datetime | None
    not_after: datetime
    not_before: datetime
    issuer_fingerprint: Fingerprint
    public_key_fingerprint: Fingerprint
    serial: str
    authority_epoch: Epoch
    registered_at: datetime
    activated_at: datetime | None
    revoked_at: datetime | None
    network_revocation_observed_at: datetime | None

    @classmethod
    def from_certificate(cls, cert: MachineCertificate) -> Self:
        """Map only public identity and separately observed admission/revocation."""
        leaf = cert.leaf
        return cls(uid=cert.uid,machine_uid=cert.machine_uid,fingerprint=leaf.fingerprint,state=cert.state,
            observed_at=cert.observed_at,not_after=leaf.not_after,not_before=leaf.not_before,
            issuer_fingerprint=leaf.issuer_fingerprint,public_key_fingerprint=leaf.public_key_fingerprint,
            serial=leaf.serial,authority_epoch=cert.authority_epoch,registered_at=cert.registered_at,
            activated_at=cert.activated_at,revoked_at=cert.revoked_at,
            network_revocation_observed_at=cert.network_revocation_observed_at)

class PrepareTransition(ProtocolModel):
    """Require the exact source state the Owner saw, plus a distinct approved destination."""

    runtime_uid: Uid
    kind: TransitionKind
    source_key_uid: Uid | None
    source_key_state: SourceKeyState | None
    source_association_uid: Uid | None
    source_association_open: Annotated[bool, Field(strict=True)] | None
    machine_uid: Uid
    machine_certificate_uid: Uid
    reason: Annotated[str, Field(strict=True,min_length=1,max_length=512)]

    @model_validator(mode="after")
    def exact_source(self) -> Self:
        """Reject ambiguous state, including a missing ordinary transition source."""
        if ((self.source_key_uid is None) != (self.source_key_state is None)
                or (self.source_association_uid is None) != (self.source_association_open is None)
                or self.kind is not TransitionKind.FORCE_MIGRATE and (
                    self.source_key_state is not SourceKeyState.ACTIVE or self.source_association_open is not True)
                or self.reason != self.reason.strip() or not self.reason.isprintable()):
            raise ValueError("Invalid transition source or reason")
        return self

    def source(self) -> TransitionSource:
        """Map the validated Owner proposal to an immutable source observation."""
        return TransitionSource(self.source_key_uid,self.source_key_state,
                                self.source_association_uid,self.source_association_open)


class TransitionView(PrepareTransition):
    """Retain the original transition and its public outcome, never a reusable credential."""

    uid: Uid
    authority_epoch: Epoch
    state: TransitionState
    created_at: datetime
    expires_at: datetime
    candidate_key_uid: Uid | None
    proven_at: datetime | None
    finished_at: datetime | None
    result_association_uid: Uid | None

    @classmethod
    def from_transition(cls, item: RuntimeKeyTransition) -> Self:
        """Expose the reviewed exact plan and progress as public metadata."""
        source = item.source
        return cls(uid=item.uid,runtime_uid=item.runtime_uid,authority_epoch=item.authority_epoch,
                   kind=item.kind,source_key_uid=source.key_uid,source_key_state=source.key_state,
                   source_association_uid=source.association_uid,source_association_open=source.association_open,
                   machine_uid=item.machine_uid,machine_certificate_uid=item.machine_certificate_uid,
                   reason=item.reason,state=item.state,created_at=item.created_at,expires_at=item.expires_at,
                   candidate_key_uid=item.candidate_key_uid,proven_at=item.proven_at,
                   finished_at=item.finished_at,result_association_uid=item.result_association_uid)

"""Validate bounded Machine observations and initial Runtime enrollment messages."""

import base64
from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from src.backend.domain.machine_certificate import MachineCertificateState
from src.backend.domain.runtime_enrollment import EnrollmentTarget, RuntimeKeyState
from src.backend.domain.runtime_operation import RuntimeOperationOutcome, RuntimeProofPurpose
from src.backend.services.models.runtime_sessions import Epoch, ProtocolModel, Uid, decode_256

Fingerprint = Annotated[str,Field(strict=True,pattern=r"^[a-f0-9]{64}$")]


class EnrollmentTargetInput(ProtocolModel):
    """Name one exact pending Runtime and current Machine association."""

    runtime_uid: Uid
    machine_uid: Uid
    machine_certificate_uid: Uid
    association_uid: Uid

    def native_target(self) -> EnrollmentTarget:
        """Translate the public exact identities into a native target."""
        return EnrollmentTarget(self.runtime_uid,self.machine_uid,self.machine_certificate_uid,self.association_uid)


class EnrollmentCredentialView(EnrollmentTargetInput):
    """Write-only response to the trusted native broker; never return from a read."""

    uid: Uid
    expires_at: datetime
    credential: str = Field(repr=False)


class EnrollmentSubmission(EnrollmentTargetInput):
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


class EnrollmentProofInput(EnrollmentTargetInput):
    """Use the original operation and public fingerprint before knowing a key UID."""

    purpose: Literal[RuntimeProofPurpose.ENROLLMENT_COMPLETE, RuntimeProofPurpose.OPERATION_RECOVERY]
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


class EnrollmentResultView(EnrollmentTargetInput):
    """Return non-secret candidate identity and its original outcome."""

    operation_uid: Uid
    authentication_key_uid: Uid
    fingerprint: Fingerprint
    state: RuntimeKeyState
    outcome: RuntimeOperationOutcome | None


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

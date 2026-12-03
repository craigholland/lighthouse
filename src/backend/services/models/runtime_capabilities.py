"""Validate public capability documents and reports before any Owner operation."""

from hashlib import sha256
import json
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from src.backend.domain.runtime_capability_policy import ClaimKind, EvidenceOutcome, VerificationProfile, required_factors
from src.backend.services.models.runtime_sessions import Counter, ProtocolModel, Uid


Name = Annotated[str, Field(strict=True, pattern=r"^[a-z][a-z0-9_]{0,63}$")]
Label = Annotated[str, Field(strict=True, min_length=1, max_length=96, pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.:@+-]*$")]
Digest = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")]
OpaqueReference = Annotated[str, Field(strict=True, min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:-]*$")]
ScopeFactor = Annotated[str, Field(strict=True, min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:+-]*$")]
Description = Annotated[str, Field(strict=True, min_length=1, max_length=240, pattern=r"^[^\x00-\x1f\x7f]+$")]
_SERVER_FACTORS = frozenset({"subject", "claim_kind", "capability_name", "revision_uid", "document_digest", "format_version",
                             "criterion_version", "accepting_epoch", "runtime_uid"})


def stable_digest(value: object) -> bytes:
    """Fingerprint validated content, independent of JSON whitespace and key order."""
    return sha256(canonical_public_bytes(value)).digest()


def canonical_public_bytes(value: object) -> bytes:
    """Serialize a narrow public value into the exact bytes used for its digest."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


class CapabilityClaimInput(ProtocolModel):
    """Capture a bounded labelled declaration, with no permission or readiness fields."""

    name: Name
    kind: ClaimKind
    description: Description
    source_kind: Literal["owner", "adapter", "agent"]
    implementation_source: OpaqueReference
    sample_uid: Uid | None

    @model_validator(mode="after")
    def validate_sample(self) -> Self:
        """Require prefilled adapter/Agent evidence to identify its observed source."""
        if (self.sample_uid is not None) != (self.source_kind != "owner"):
            raise ValueError("Declaration source and sample identity do not agree")
        return self


class CapabilityDocumentInput(ProtocolModel):
    """Versioned immutable full documentation of the selected subject's claims."""

    version: Annotated[int, Field(strict=True, ge=1, le=1)]
    claims: Annotated[tuple[CapabilityClaimInput, ...], Field(max_length=16)]

    @model_validator(mode="after")
    def require_unique_names(self) -> Self:
        """A verification names exactly one declaration within this revision."""
        if len({claim.name for claim in self.claims}) != len(self.claims):
            raise ValueError("Capability names must be unique within a revision")
        return self

    def digest(self) -> bytes:
        """Bind Owner confirmation to the entire validated document."""
        return stable_digest(self.model_dump(mode="json"))


class CapabilityPublicationInput(ProtocolModel):
    """Require an exact compare-and-set publication against the prior revision."""

    expected_revision_uid: Uid | None
    expected_high_water: Counter
    document: CapabilityDocumentInput
    document_digest: Digest

    @model_validator(mode="after")
    def validate_publication(self) -> Self:
        """Reject an inconsistent starting pointer or digest before taking a grant."""
        if ((self.expected_revision_uid is None) != (self.expected_high_water == 0)
                or self.document.digest().hex() != self.document_digest):
            raise ValueError("Invalid capability publication binding")
        return self


class PublicEvidenceReport(ProtocolModel):
    """Pass bounded public provenance, not upload paths, URLs, or Owner attribution."""

    capability: Name
    claim_kind: ClaimKind
    profile: VerificationProfile
    criterion: Name
    criterion_version: Label
    criterion_digest: Digest
    outcome: EvidenceOutcome
    implementation_source: OpaqueReference
    reference: OpaqueReference
    evidence_digest: Digest
    digest_source: Literal["measured", "supplied"]
    evidence_run_uid: Uid
    producer: Label
    verifier: Label
    tested_at: AwareDatetime
    factors: Annotated[dict[Name, ScopeFactor | None], Field(max_length=24)]

    @model_validator(mode="after")
    def validate_factors(self) -> Self:
        """Bind each method to its exact fixed set; unknown values cannot produce a pass."""
        keys = required_factors(self.profile) - _SERVER_FACTORS
        if self.factors.keys() != keys:
            raise ValueError("Evidence factors do not match the selected profile")
        if self.outcome is EvidenceOutcome.PASSED and any(value is None for value in self.factors.values()):
            raise ValueError("Passing report requires all measured factors")
        if self.claim_kind is ClaimKind.AGENT and self.profile in {VerificationProfile.CONFORMANCE, VerificationProfile.ENVIRONMENT}:
            raise ValueError("Integration evidence cannot establish Agent performance")
        if self.profile is VerificationProfile.DEMONSTRATION and self.claim_kind is not ClaimKind.AGENT:
            raise ValueError("Agent demonstration requires an Agent claim")
        return self

class CapabilityAcceptanceInput(ProtocolModel):
    """Require the exact current result identity, never choose a pass by timestamp."""

    expected_verification_uid: Uid | None
    report: PublicEvidenceReport


class CapabilityWithdrawalInput(ProtocolModel):
    """Withdraw a real current result with no replacement outcome or tested-at time."""

    expected_verification_uid: Uid
    reason: Description

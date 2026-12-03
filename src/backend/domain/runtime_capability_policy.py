"""Classify the four approved evidence profiles without claiming role or execution authority."""
from dataclasses import dataclass
from enum import StrEnum


class ClaimKind(StrEnum):
    """Keep integration behavior distinct from a claim about Agent capability."""

    INTEGRATION = "integration"
    AGENT = "agent"


class VerificationProfile(StrEnum):
    """Expose only the four approved initial method profiles."""

    STRUCTURE = "manifest_structure_v1"
    CONFORMANCE = "adapter_conformance_v1"
    ENVIRONMENT = "environment_snapshot_v1"
    DEMONSTRATION = "agent_demonstration_v1"


class EvidenceOutcome(StrEnum):
    """Store the actual finite result, not an inferred readiness badge."""

    PASSED = "passed"
    FAILED = "failed"
    UNSUPPORTED = "unsupported"
    INCONCLUSIVE = "inconclusive"


class Applicability(StrEnum):
    """Keep a previous acceptance distinct from present scope."""

    APPLICABLE = "applicable"
    STALE = "stale"
    INCONCLUSIVE = "inconclusive"
    FAILED = "failed"
    UNSUPPORTED = "unsupported"
    WITHDRAWN = "withdrawn"


_COMMON = frozenset({
    "subject", "claim_kind", "capability_name", "revision_uid", "document_digest",
    "format_version", "criterion_version", "accepting_epoch",
})
_BUILD = frozenset({"adapter_id", "adapter_version", "adapter_build_digest", "wire_profile_digest",
                   "platform_dependencies_digest"})
_ENVIRONMENT = frozenset({"runtime_uid", "integration_uid", "environment_uid", "configuration_fingerprint",
                          "context_generation_uid", "authentication_key_uid", "machine_certificate_uid",
                          "association_uid", "session_fence"})
_ACTUAL = frozenset({"agent_uid", "operation_uid", "run_uid", "g2_approval_uid", "result_digest"})


def required_factors(profile: VerificationProfile) -> frozenset[str]:
    """Return fixed change-driven dependencies, never caller-selected exclusions."""
    match profile:
        case VerificationProfile.STRUCTURE:
            return _COMMON
        case VerificationProfile.CONFORMANCE:
            return _COMMON | _BUILD | {"test_fixture_digest"}
        case VerificationProfile.ENVIRONMENT:
            return _COMMON | _BUILD | _ENVIRONMENT
        case VerificationProfile.DEMONSTRATION:
            return _COMMON | _BUILD | _ENVIRONMENT | _ACTUAL
        case _:
            raise ValueError("Unknown verification profile")


@dataclass(frozen=True, slots=True)
class AcceptedEvidenceScope:
    """Keep just the compared public scope, separate from original historical evidence."""

    profile: VerificationProfile
    outcome: EvidenceOutcome
    factors: tuple[tuple[str, str | None], ...]
    withdrawn: bool = False


def applicability(result: AcceptedEvidenceScope, current: dict[str, str | None], *,
                  active_revision: bool, current_head: bool, eligible_authority: bool) -> Applicability:
    """Classify only the current accepted criterion; a later failure supersedes earlier success.

    Unknown required factors cannot establish current applicability. This pure
    function is deliberately independent of clocks, access and execution.
    """
    if result.withdrawn:
        return Applicability.WITHDRAWN
    if not active_revision or not current_head or not eligible_authority:
        return Applicability.STALE
    required = required_factors(result.profile)
    compared = dict(result.factors)
    if len(compared) != len(result.factors) or not required <= compared.keys():
        return Applicability.INCONCLUSIVE
    mismatch = any(compared[key] is not None and current.get(key) is not None and compared[key] != current[key]
                   for key in required)
    if mismatch:
        return Applicability.STALE
    if result.outcome is EvidenceOutcome.FAILED:
        return Applicability.FAILED
    if result.outcome is EvidenceOutcome.UNSUPPORTED:
        return Applicability.UNSUPPORTED
    if result.outcome is EvidenceOutcome.INCONCLUSIVE or any(not compared[key] or not current.get(key) for key in required):
        return Applicability.INCONCLUSIVE
    return Applicability.APPLICABLE

"""Test the approved fixed profile comparisons with synthetic scope factors only."""
from dataclasses import replace
import unittest

from src.backend.domain.runtime_capability_policy import (
    AcceptedEvidenceScope, Applicability, EvidenceOutcome, VerificationProfile, applicability, required_factors,
)


class VerificationProfileTests(unittest.TestCase):
    def test_structural_scope_ignores_key_and_context_but_not_owner_epoch(self):
        profile = VerificationProfile.STRUCTURE
        scope = dict.fromkeys(required_factors(profile), "known")
        result = AcceptedEvidenceScope(profile, EvidenceOutcome.PASSED, tuple(scope.items()))
        arguments = dict(active_revision=True, current_head=True, eligible_authority=True)
        self.assertIs(applicability(result,scope | {"authentication_key_uid":"new","context_generation_uid":None},**arguments),
                      Applicability.APPLICABLE)
        self.assertIs(applicability(result,scope | {"accepting_epoch":"new"},**arguments), Applicability.STALE)
        self.assertIs(applicability(replace(result,outcome=EvidenceOutcome.FAILED),scope,**arguments), Applicability.FAILED)

    def test_unknown_context_never_proves_a_current_environment_or_demonstration(self):
        arguments = dict(active_revision=True, current_head=True, eligible_authority=True)
        for profile in (VerificationProfile.ENVIRONMENT, VerificationProfile.DEMONSTRATION):
            scope = dict.fromkeys(required_factors(profile), "known")
            result = AcceptedEvidenceScope(profile,EvidenceOutcome.PASSED,tuple(scope.items()))
            self.assertIs(applicability(result,scope | {"context_generation_uid":None},**arguments),
                          Applicability.INCONCLUSIVE)
            self.assertIs(applicability(replace(result,withdrawn=True),scope,**arguments), Applicability.WITHDRAWN)

    def test_profile_scope_changes_and_superseding_nonpasses_remain_distinct(self):
        active = dict(active_revision=True, current_head=True, eligible_authority=True)
        for profile in VerificationProfile:
            scope = dict.fromkeys(required_factors(profile), "old")
            result = AcceptedEvidenceScope(profile, EvidenceOutcome.PASSED, tuple(scope.items()))
            with self.subTest(profile=profile):
                self.assertIs(applicability(result, scope, **active), Applicability.APPLICABLE)
                for field in ("revision_uid", "format_version", "criterion_version", "accepting_epoch"):
                    self.assertIs(applicability(result, scope | {field:"changed"}, **active), Applicability.STALE)
                for factor in ("adapter_version", "configuration_fingerprint", "context_generation_uid",
                               "authentication_key_uid", "machine_certificate_uid", "association_uid", "session_fence"):
                    depends = profile is not VerificationProfile.STRUCTURE and (
                        factor == "adapter_version"
                        or profile in (VerificationProfile.ENVIRONMENT, VerificationProfile.DEMONSTRATION)
                    )
                    self.assertIs(applicability(result, scope | {factor:"changed"}, **active),
                                  Applicability.STALE if depends else Applicability.APPLICABLE)
                    self.assertIs(applicability(result, scope | {factor:None}, **active),
                                  Applicability.INCONCLUSIVE if depends else Applicability.APPLICABLE)
                for name in active:
                    self.assertIs(applicability(result, scope, **(active | {name:False})), Applicability.STALE)
                for outcome, label in (
                        (EvidenceOutcome.FAILED, Applicability.FAILED),
                        (EvidenceOutcome.UNSUPPORTED, Applicability.UNSUPPORTED),
                        (EvidenceOutcome.INCONCLUSIVE, Applicability.INCONCLUSIVE),
                ):
                    self.assertIs(applicability(replace(result, outcome=outcome), scope, **active), label)
                self.assertIs(applicability(replace(result, withdrawn=True), scope, **active), Applicability.WITHDRAWN)

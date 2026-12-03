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

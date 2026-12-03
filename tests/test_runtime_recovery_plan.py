"""Verify Pass 4 recovery is conservative and preserves inaccessible history."""

from datetime import UTC, datetime
import unittest
from uuid import uuid4

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.runtime_recovery_plan import plan_pass4_recovery
from src.backend.domain.runtime_trust_inventory import (
    ManifestCapture, ParticipationCapture, Pass4TrustCapture, VerificationCapture,
)


class Pass4RecoveryPlanTests(unittest.TestCase):
    def test_missing_mode_holds_draining_and_records_exact_gaps(self):
        runtime, agent, manifest = uuid4(), uuid4(), uuid4()
        resident_head = ManifestCapture(manifest,agent,runtime,uuid4(),"1"*64,1)
        captured_head = ManifestCapture(manifest,agent,runtime,uuid4(),"2"*64,3)
        verification = VerificationCapture(uuid4(),captured_head.revision_uid,"3"*64,"4"*64,"5"*64)
        resident = Pass4TrustCapture((ParticipationCapture(runtime,"normal",0,None,None),),(resident_head,),())
        captured = Pass4TrustCapture((),(captured_head,),(verification,))
        plan = plan_pass4_recovery(captured,resident)
        self.assertEqual((plan.modes[0].mode,plan.modes[0].version,plan.modes[0].held),("draining",1,True))
        self.assertEqual(plan.manifest_gaps,(captured_head,))
        self.assertEqual(plan.verification_gaps,(verification,))

    def test_current_capture_keeps_draining_and_an_immutable_collision_holds(self):
        runtime, agent, manifest, revision = uuid4(), uuid4(), uuid4(), uuid4()
        selected = ParticipationCapture(runtime,"draining",9,uuid4(),datetime.now(UTC))
        old = ParticipationCapture(runtime,"normal",0,None,None)
        head = ManifestCapture(manifest,agent,runtime,revision,"1"*64,3)
        result = plan_pass4_recovery(Pass4TrustCapture((selected,),(head,),()),
                                     Pass4TrustCapture((old,),(),()))
        self.assertEqual((result.modes[0].mode,result.modes[0].version,result.modes[0].held),("draining",9,False))
        conflict = ManifestCapture(manifest,agent,runtime,revision,"2"*64,3)
        with self.assertRaises(OwnerRecoveryRequiredError):
            plan_pass4_recovery(Pass4TrustCapture((selected,),(head,),()),Pass4TrustCapture((old,),(conflict,),()))

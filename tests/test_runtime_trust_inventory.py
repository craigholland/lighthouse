"""Verify exact protected snapshots and fail-closed public inventory bounds."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from uuid import uuid4

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.owner_operator import OperatorBinding
from src.backend.domain.owner_security import DatabaseIdentity, SecurityMode
from src.backend.domain.runtime_trust_inventory import INVENTORY_MAX_BYTES, RuntimeTrustInventory, TrustEntry, TrustKind
from src.backend.infrastructure.adapters.runtime_trust_inventory import ProtectedRuntimeTrustFile
from src.backend.services.models.runtime_trust_inventory import inventory_bytes, parse_inventory
from src.backend.services.runtime_trust_recovery import RuntimeTrustRecovery


class RuntimeTrustInventoryTests(unittest.TestCase):
    def setUp(self):
        self.binding = OperatorBinding(uuid4(),uuid4(),uuid4(),3,4,DatabaseIdentity(210,11),
                                       SecurityMode.RECOVERY_PENDING)
        b = self.binding
        self.inventory = RuntimeTrustInventory(b.installation_uid,b.owner_uid,b.database,b.prior_epoch,
            b.operation_uid,None,b.operation_uid,datetime.now(UTC),
            (TrustEntry(TrustKind.RETIRED_KEY,uuid4(),"revoked","f"*64,1),),())

    def test_canonical_round_trip_and_reject_duplicate_unknown_oversized_or_wrong_epoch_records(self):
        original = inventory_bytes(self.inventory)
        restored,digest = parse_inventory(original)
        self.assertEqual(restored,self.inventory)
        self.assertEqual(len(digest),64)
        for invalid in (
            original.replace(b'"version":1',b'"version":1,"version":1'),
            original.replace(b'"state":"revoked"',b'"state":"revoked","verifier":"not allowed"'),
            b" "*(INVENTORY_MAX_BYTES+1),
        ):
            with self.assertRaises(ValueError):
                parse_inventory(invalid)
        with self.assertRaises(ValueError):
            inventory_bytes(replace(self.inventory,entries=(replace(self.inventory.entries[0],epoch=4),)))

    def test_protected_restore_and_current_recovery_bindings_cannot_be_substituted(self):
        with TemporaryDirectory() as tmp:
            final_path = Path(tmp)/"runtime-trust-recovery.json"
            restore_path = Path(tmp)/"runtime-trust-restore.json"
            recovery = RuntimeTrustRecovery(Mock(),Mock(),ProtectedRuntimeTrustFile(final_path),
                                            ProtectedRuntimeTrustFile(restore_path))
            with self.assertRaises(OwnerRecoveryRequiredError):
                recovery.prepare(self.binding)
            final_path.write_bytes(inventory_bytes(self.inventory))
            self.assertEqual(recovery.prepare(self.binding)[0],self.inventory)
            with self.assertRaises(OwnerRecoveryRequiredError):
                recovery.prepare(replace(self.binding,database=DatabaseIdentity(211,11)))
            uid = uuid4()
            captured = replace(self.inventory,operation_uid=uid,restore_intent_uid=uid,
                               source_database=DatabaseIdentity(211,12),recovery_operation_uid=None)
            restore_path.write_bytes(inventory_bytes(captured))
            final = replace(captured,recovery_operation_uid=self.binding.operation_uid)
            final_path.write_bytes(inventory_bytes(final))
            with self.assertRaises(OwnerRecoveryRequiredError):
                recovery.prepare(self.binding)
            self.assertEqual(recovery.prepare(self.binding,uid)[0],final)
            final_path.write_bytes(inventory_bytes(replace(final,allowlist=("a"*64,))))
            with self.assertRaises(OwnerRecoveryRequiredError):
                recovery.prepare(self.binding,uid)

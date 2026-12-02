"""Focused synthetic tests for the Owner recovery-gate foundation."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.owner_security import InstallationSecurity, SecurityMode
from src.backend.infrastructure.adapters.owner_control import ProtectedOwnerControlFile
from src.backend.services.owner_admission import require_ready_installation


class OwnerControlTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.path = Path(workspace.name) / "control.json"
        self.reader = ProtectedOwnerControlFile(self.path)
        self.fixture = {
            "version": 1,
            "installation_uid": str(uuid4()),
            "owner_uid": str(uuid4()),
            "authority_epoch": 2,
            "initialized": True,
            "recovery_code_uid": str(uuid4()),
            "recovery_code_verifier": "a" * 64,
            "database": {"system_identifier": 2**63 + 1, "database_oid": 17},
            "mode": "ready",
            "pending_operation_uid": None,
            "pending_authority_epoch": None,
        }

    def write(self, **changes):
        self.path.write_text(json.dumps(self.fixture | changes), encoding="utf-8")

    def test_agreement_allows_gate_but_exposes_no_verifier(self):
        self.write()
        view = self.reader.read_ready()
        self.assertEqual(view.installation_uid, UUID(self.fixture["installation_uid"]))
        self.assertFalse(hasattr(view, "recovery_code_verifier"))
        require_ready_installation(view, InstallationSecurity(
            view.installation_uid, view.owner_uid, view.authority_epoch, SecurityMode.READY,
            view.database,
        ))

    def test_missing_or_mismatched_database_state_denies(self):
        self.write()
        view = self.reader.read_ready()
        db = InstallationSecurity(
            view.installation_uid, view.owner_uid, view.authority_epoch,
            SecurityMode.READY, view.database,
        )
        for changed in (
            None, replace(db, installation_uid=uuid4()), replace(db, owner_uid=uuid4()),
            replace(db, authority_epoch=1), replace(db, mode=SecurityMode.RECOVERY_PENDING),
            replace(db, database=replace(db.database, system_identifier=99)),
            replace(db, database=replace(db.database, database_oid=18)),
        ):
            with self.subTest(changed=changed), self.assertRaises(OwnerRecoveryRequiredError):
                require_ready_installation(view, changed)

    def test_bad_fields_fail_closed(self):
        for changes in (
            {"version": True}, {"version": 2}, {"mode": "recovery_required"},
            {"initialized": 1}, {"pending_operation_uid": str(uuid4())},
            {"pending_authority_epoch": 3}, {"authority_epoch": 0},
            {"owner_uid": str(UUID(int=0))}, {"recovery_code_verifier": "not-a-verifier"},
            {"database": {"system_identifier": 1, "database_oid": 2**32}},
            {"extra": False},
        ):
            with self.subTest(changes=changes), self.assertRaises(OwnerRecoveryRequiredError):
                self.write(**changes)
                self.reader.read_ready()

    def test_missing_corrupt_duplicate_and_oversized_records_deny(self):
        with self.assertRaises(OwnerRecoveryRequiredError):
            self.reader.read_ready()
        for value in (b"\xff", b"null", b"{" * 9_000, b'{"version":1,"version":1}'):
            self.path.write_bytes(value)
            with self.assertRaisesRegex(OwnerRecoveryRequiredError, r"^Owner administration requires recovery\.$"):
                self.reader.read_ready()

    def test_fresh_read_observes_atomic_replacement(self):
        self.write()
        self.assertEqual(self.reader.read_ready().authority_epoch, 2)
        replacement = self.path.with_suffix(".tmp")
        replacement.write_text(json.dumps(self.fixture | {"authority_epoch": 3}), encoding="utf-8")
        replacement.replace(self.path)
        self.assertEqual(self.reader.read_ready().authority_epoch, 3)


if __name__ == "__main__":
    unittest.main()

"""Focused synthetic tests for the Owner recovery-gate foundation."""

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from src.backend.domain.errors.owner_security import OwnerAuthorizationError, OwnerRecoveryRequiredError
from src.backend.domain.owner_security import InstallationSecurity, SecurityMode
from src.backend.infrastructure.adapters.owner_control import ProtectedOwnerControlFile
from src.backend.services.owner_admission import require_ready_installation
from src.backend.services.owner_transition_authority import require_operator_binding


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

    def test_latch_and_pending_records_cannot_reopen_ordinary_authority(self):
        operation = str(uuid4())
        verifier = sha256(bytes(range(32))).hexdigest()
        capability = {"verifier": verifier, "expires_at": "2026-12-02T02:15:00Z"}
        for mode in ("bootstrap_pending", "security_pending", "recovery_pending", "recovery_required"):
            details = {"mode": mode}
            if mode == "bootstrap_pending":
                details |= {"initialized": False, "authority_epoch": 1, "recovery_code_uid": None,
                            "recovery_code_verifier": None}
            if mode != "recovery_required":
                details |= {"pending_operation_uid": operation,
                            "pending_authority_epoch": 1 if mode == "bootstrap_pending" else 3,
                            "capability": capability}
            self.write(**details)
            state = self.reader.read_protected()
            self.assertEqual(state.mode, mode)
            self.assertNotIn(verifier, repr(state))
            self.assertNotIn("recovery_code_verifier", repr(state))
            with self.assertRaises(OwnerRecoveryRequiredError):
                self.reader.read_ready()
        self.assertIsNone(state.capability)
        self.assertIsNone(state.pending_operation_uid)

    def test_capability_exact_secret_and_authoritative_time_window(self):
        self.write(mode="recovery_pending", pending_operation_uid=str(uuid4()), pending_authority_epoch=3,
                   capability={"verifier": sha256(bytes(range(32))).hexdigest(),
                               "expires_at": "2026-12-02T02:15:00Z"})
        cap = self.reader.read_protected().capability
        start = datetime(2026, 12, 2, 2, 0, tzinfo=UTC)
        self.assertTrue(cap.permits(bytes(range(32)), start))
        self.assertFalse(cap.permits(bytes(32), start))
        self.assertFalse(cap.permits(bytes(range(31)), start))
        self.assertFalse(cap.permits(bytes(range(32)), start - timedelta(seconds=1)))
        self.assertFalse(cap.permits(bytes(range(32)), start + timedelta(minutes=15)))

    def test_operator_authority_is_only_for_exact_operation_mode_and_database(self):
        uid = uuid4()
        secret = bytes(range(32))
        self.write(mode="recovery_pending", pending_operation_uid=str(uid), pending_authority_epoch=3,
                   capability={"verifier": sha256(secret).hexdigest(), "expires_at": "2026-12-02T02:15:00Z"})
        state = self.reader.read_protected()
        options = {"mode": SecurityMode.RECOVERY_PENDING, "database": state.database,
                   "now": datetime(2026, 12, 2, 2, 1, tzinfo=UTC)}
        binding = require_operator_binding(state, uid, secret, **options)
        self.assertEqual(binding.operation_uid, uid)
        self.assertEqual((binding.prior_epoch, binding.next_epoch), (2, 3))
        self.assertFalse(hasattr(binding, "verifier"))
        for change in ({"mode": SecurityMode.BOOTSTRAP_PENDING}, {"mode": SecurityMode.READY},
                       {"database": replace(state.database, database_oid=22)}):
            with self.assertRaises(OwnerAuthorizationError):
                require_operator_binding(state, uid, secret, **(options | change))
        with self.assertRaises(OwnerAuthorizationError):
            require_operator_binding(state, uuid4(), secret, **options)
        with self.assertRaises(OwnerAuthorizationError):
            require_operator_binding(state, uid, bytes(32), **options)

    def test_invalid_pending_envelopes_cannot_select_an_operation(self):
        scope = {"mode": "recovery_pending", "pending_operation_uid": str(uuid4()),
                 "pending_authority_epoch": 3,
                 "capability": {"verifier": "a" * 64, "expires_at": "2026-12-02T02:15:00Z"}}
        for change in (
            {"pending_authority_epoch": 2}, {"pending_operation_uid": None}, {"initialized": False},
            {"capability": None}, {"mode": "ready"}, {"mode": "recovery_required"},
            {"capability": {"verifier": "a" * 64, "expires_at": "2026-12-02T02:15:00+00:00"}},
            {"capability": scope["capability"] | {"secret": "synthetic"}},
        ):
            self.write(**(scope | change))
            with self.assertRaises(OwnerRecoveryRequiredError):
                self.reader.read_protected()

    def test_fresh_read_observes_atomic_replacement(self):
        self.write()
        self.assertEqual(self.reader.read_ready().authority_epoch, 2)
        replacement = self.path.with_suffix(".tmp")
        replacement.write_text(json.dumps(self.fixture | {"authority_epoch": 3}), encoding="utf-8")
        replacement.replace(self.path)
        self.assertEqual(self.reader.read_ready().authority_epoch, 3)


if __name__ == "__main__":
    unittest.main()

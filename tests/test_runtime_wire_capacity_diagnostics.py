"""Check that private wire diagnostics retain recent sanitized failures."""

from contextlib import ExitStack, redirect_stdout
from datetime import UTC, datetime, timedelta
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_presence import PresenceAdmissionExhaustedError, PresenceAdmissionHeldError
from tests.runtime_wire import capacity_diagnostics as diagnostics


class CapacityDiagnosticTests(unittest.TestCase):
    def test_first_and_recent_samples_keep_only_safe_failure_facts(self):
        outcomes = (
            (PresenceAdmissionExhaustedError, "denied"),
            (PresenceAdmissionHeldError, "admission_held"),
            (OwnerRecoveryRequiredError, "recovery_required"),
            (PersistenceError, "storage_unconfirmed"),
        )
        with TemporaryDirectory() as directory, ExitStack() as stack:
            ring = Path(directory) / "recent.json"
            stack.enter_context(patch.object(diagnostics, "_FAILURE_RING", ring))
            console = stack.enter_context(redirect_stdout(StringIO()))
            cls = diagnostics.RuntimePresenceIssuance
            failure = [None]

            def fail(_service, _request, _certificate):
                raise failure[0]

            stack.enter_context(patch.object(cls, "issue", fail))
            for owner, method in ((cls, "_replay"), (diagnostics.SqlRegistryRepository, "serialize"),
                                  (diagnostics.SqlRuntimePresenceIssuanceStore, "open_counts"),
                                  (diagnostics.SqlRuntimePresenceIssuanceStore, "_charge")):
                stack.enter_context(patch.object(owner, method, getattr(owner, method)))
            stack.enter_context(patch.object(diagnostics.repository,"PresenceIssuanceWindow",
                                             diagnostics.repository.PresenceIssuanceWindow))
            diagnostics.install()
            for index in range(1, 29):
                kind, _ = outcomes[(index - 1) % len(outcomes)]
                failure[0] = kind()
                failure[0].add_note("never print this exception payload")
                request = SimpleNamespace(purpose="heartbeat", intent_number=index, recovery_number=None)
                with self.assertRaises(kind) as raised:
                    cls.issue(object(), request, "never print this certificate")
                self.assertIs(raised.exception, failure[0])
            recent = ring.read_text(encoding="utf-8")
            records = json.loads(recent)
            self.assertEqual(len(records), 24)
            self.assertEqual([record["request"] for record in records], list(range(5, 29)))
            self.assertEqual([record["outcome"] for record in records[-4:]], [item[1] for item in outcomes])
            self.assertNotIn("never print", recent + console.getvalue())
            self.assertEqual(console.getvalue().count("fixture-capacity-sample "), 24)

    def test_actual_charge_guard_reports_scope_stage_and_read_values_without_extra_query(self):
        now = datetime(2026,12,3,15,tzinfo=UTC)
        earlier = now-timedelta(seconds=1)
        cases = (
            (None,(now+timedelta(microseconds=1),),"window_charge","now_minus_last_ms",-.001),
            ("fake-cert",(now,earlier),"window_construction","ordered",False),
            ("fake-cert",(now.replace(tzinfo=None),),"window_construction","window_timezone_valid",False),
            (None,(now,)*751,"window_construction","count_valid",False),
        )
        with TemporaryDirectory() as directory, ExitStack() as stack:
            ring = Path(directory)/"recent.json"
            stack.enter_context(patch.object(diagnostics,"_FAILURE_RING",ring))
            stack.enter_context(redirect_stdout(StringIO()))
            owner = diagnostics.RuntimePresenceIssuance
            repo = diagnostics.SqlRuntimePresenceIssuanceStore

            def issue(service, _request, _fingerprint):
                return service.store._charge(service.certificate,now)

            stack.enter_context(patch.object(owner,"issue",issue))
            for cls, method in ((owner,"_replay"),(diagnostics.SqlRegistryRepository,"serialize"),
                                (repo,"open_counts"),(repo,"_charge"),
                                (diagnostics.repository,"PresenceIssuanceWindow")):
                stack.enter_context(patch.object(cls,method,getattr(cls,method)))
            diagnostics.install()
            for ordinal,(certificate,values,stage,field,expected) in enumerate(cases*7,1):
                with self.subTest(field=field):
                    db = Mock()
                    db.execute.return_value.one_or_none.return_value = SimpleNamespace(uid="masked",accepted=values)
                    store = repo(db)
                    service = SimpleNamespace(store=store,certificate=certificate)
                    request = SimpleNamespace(purpose="heartbeat",intent_number=ordinal,recovery_number=None)
                    with self.assertRaises(PresenceAdmissionHeldError):
                        owner.issue(service,request,"secret-not-emitted")
                    # One existing SELECT, no second diagnostic query and no write.
                    self.assertEqual(db.execute.call_count,1)
                    records = json.loads(ring.read_text(encoding="utf-8"))
                    record = records[-1]
                    self.assertEqual(record["charge_scope"],"global" if certificate is None else "certificate")
                    self.assertEqual(record["last_step"],stage)
                    self.assertEqual(record["guard"][field],expected)
                    self.assertEqual(record["guard"]["count"],len(values))
                    self.assertEqual(record["intent_number"],ordinal)
                    self.assertNotIn("secret-not-emitted",json.dumps(record))
                    self.assertNotIn("fake-cert",json.dumps(record))
            self.assertEqual([row["intent_number"] for row in records],list(range(5,29)))
            self.assertEqual(records[-1]["charge_scope"],"global")

    def test_valid_and_clipped_facts_exclude_raw_timestamps(self):
        now = datetime(2026,12,3,15,tzinfo=UTC)
        result = diagnostics.guard_facts((now-timedelta(seconds=100),),now)
        self.assertTrue(result["count_valid"])
        self.assertTrue(result["timestamp_types_valid"])
        self.assertTrue(result["window_timezone_valid"])
        self.assertTrue(result["ordered"])
        self.assertEqual(result["now_minus_last_ms"],60000)
        self.assertTrue(result["delta_clipped"])
        self.assertNotIn("2026",json.dumps(result))
        self.assertIsNone(diagnostics.guard_facts(("not a timestamp",),now)["now_minus_last_ms"])

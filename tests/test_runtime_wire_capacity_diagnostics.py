"""Check that private wire diagnostics retain recent sanitized failures."""

from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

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

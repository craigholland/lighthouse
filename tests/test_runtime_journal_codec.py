"""Test strict journal state and synthetic restart serialization independently of custody."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
import json
import unittest
from uuid import uuid4

from src.backend.domain.errors.runtime_client import RuntimeJournalHeldError
from src.backend.domain.runtime_client_attempt import (
    OriginalExecution, RuntimeAttemptPhase, RuntimeExecutionAttempt, RuntimeJournalBinding, RuntimeJournalState,
)
from src.backend.domain.runtime_session import RuntimeBinding, SessionMode
from src.backend.services.models.runtime_journal import binding_entropy, decode_journal, encode_journal


class RuntimeJournalCodecTests(unittest.TestCase):
    """Keep raw material redacted and reject ambiguous journal states before use."""

    def setUp(self) -> None:
        chosen = RuntimeBinding(*(uuid4() for _ in range(5)))
        self.binding = RuntimeJournalBinding(uuid4(), 1, "synthetic-audience", chosen, uuid4())
        started = datetime(2026, 12, 2, tzinfo=UTC)
        self.secret = bytes(range(128, 160))
        self.execution = RuntimeExecutionAttempt(uuid4(), SessionMode.CREATE, self.secret)
        original = OriginalExecution(uuid4(), self.execution.uid, 1, 1, started, started + timedelta(seconds=60))
        self.state = RuntimeJournalState(1, 42, self.binding, RuntimeAttemptPhase.SESSION_CONFIRMED,
                                         confirmed_execution=self.execution, original=original)

    def test_exact_saved_representation_retains_original_and_secret(self) -> None:
        data = encode_journal(self.state, self.binding)
        state = decode_journal(data, self.binding)
        self.assertEqual(state, self.state)
        self.assertNotIn(repr(self.secret), repr(state))
        self.assertNotIn(repr(self.secret), repr(self.execution))

    def test_changed_binding_version_revision_and_unknown_fields_are_held(self) -> None:
        data = encode_journal(self.state, self.binding)
        changed = replace(self.binding, authority_epoch=2)
        self.assertNotEqual(binding_entropy(self.binding), binding_entropy(changed))
        with self.assertRaises(RuntimeJournalHeldError):
            decode_journal(data, changed)
        with self.assertRaises(RuntimeJournalHeldError):
            decode_journal(data.replace(b'"version":1', b'"version":1,"version":1'), self.binding)
        raw = json.loads(data)
        for changes in ({"version": 2}, {"version": True}, {"unknown": 1}, {"revision": True},
                        {"original": None}, {"heartbeat_sequence": 2}):
            with self.subTest(changes=changes), self.assertRaises(RuntimeJournalHeldError):
                decode_journal(json.dumps(raw | changes).encode(), self.binding)

    def test_pending_replacement_preserves_the_old_confirmed_execution(self) -> None:
        replacing = replace(self.state, phase=RuntimeAttemptPhase.REPLACEMENT_UNCERTAIN,
                            pending_execution=RuntimeExecutionAttempt(uuid4(), SessionMode.REPLACE, b"a" * 32))
        reopened = decode_journal(encode_journal(replacing, self.binding), self.binding)
        self.assertEqual(reopened.confirmed_execution, self.execution)
        self.assertEqual(reopened.pending_execution, replacing.pending_execution)
        self.assertEqual(reopened.original, self.state.original)

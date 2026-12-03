"""Exercise exact boundaries of the approved A1 admission profile."""

from datetime import UTC, datetime, timedelta
import unittest
from unittest.mock import patch

from src.backend.services.api.runtime_session_api import _ProofRate

from src.backend.domain.errors.runtime_presence import PresenceAdmissionExhaustedError, PresenceAdmissionHeldError
from src.backend.domain.runtime_presence_admission import (
    PresenceIssuanceWindow, require_presence_slot,
)


class PresenceAdmissionTests(unittest.TestCase):
    """Check native policy only, not measured load or durable transaction behavior."""

    def test_rolling_window_holds_clock_regression_not_just_fixed_minutes(self):
        start = datetime(2026, 12, 2, 22, 59, 59, tzinfo=UTC)
        original = PresenceIssuanceWindow((start,) * 750)
        with self.assertRaises(PresenceAdmissionExhaustedError):
            original.charge(start + timedelta(seconds=59, microseconds=999999))
        with self.assertRaises(PresenceAdmissionHeldError):
            original.charge(start - timedelta(microseconds=1))
        with self.assertRaises(PresenceAdmissionHeldError):
            PresenceIssuanceWindow((start,) * 751)
        available = PresenceIssuanceWindow((start,) * 749)
        self.assertEqual(len(available.charge(start).accepted), 750)
        boundary = start + timedelta(seconds=60)
        self.assertEqual(original.charge(boundary).accepted, (boundary,))
        self.assertEqual(len(original.accepted), 750)

    def test_presence_global_and_pair_limits_do_not_share_global_legacy_capacity(self):
        require_presence_slot(presence_open=399, presence_pair=2, legacy_pair=1)
        with self.assertRaises(PresenceAdmissionExhaustedError):
            require_presence_slot(presence_open=400, presence_pair=0, legacy_pair=0)
        with self.assertRaises(PresenceAdmissionExhaustedError):
            require_presence_slot(presence_open=11, presence_pair=1, legacy_pair=3)
        with self.assertRaises(PresenceAdmissionHeldError):
            require_presence_slot(presence_open=11, presence_pair=-1, legacy_pair=0)

    def test_presence_attempt_restart_does_not_reset_or_borrow_legacy_budget(self):
        """Prove process-local reset and independence from the reserved legacy class."""
        presence = _ProofRate(per_certificate=1200, global_limit=1200)
        legacy = _ProofRate()
        with patch("src.backend.services.api.runtime_session_api.monotonic", return_value=10) as clock:
            self.assertTrue(all(presence.take("shared") for _ in range(1200)))
            self.assertFalse(presence.take("shared"))
            self.assertFalse(presence.take("other"))
            self.assertTrue(all(legacy.take("shared") for _ in range(60)))
            self.assertFalse(legacy.take("shared"))
            self.assertTrue(all(legacy.take(str(n)) for n in range(180)))
            self.assertFalse(legacy.take("unused"))
            self.assertTrue(_ProofRate(per_certificate=1200, global_limit=1200).take("shared"))
            self.assertTrue(_ProofRate().take("shared"))
            self.assertFalse(presence.take("shared"))
            self.assertFalse(legacy.take("shared"))
            clock.return_value = 70
            self.assertTrue(presence.take("shared"))
            self.assertTrue(legacy.take("shared"))

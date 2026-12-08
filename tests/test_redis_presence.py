"""Exercise production presence Lua against an explicitly disposable Redis server."""

from datetime import UTC, datetime, timedelta
import os
import unittest
from uuid import uuid4

from redis import Redis

from src.backend.domain.runtime_observation import ObservationSource, OperationalState, RuntimeObservation
from src.backend.domain.runtime_participation import ConnectionState, RuntimeChallenge, RuntimeSession
from src.backend.infrastructure.adapters.redis_presence import RedisRuntimePresence


class RedisPresenceTests(unittest.TestCase):
    """Use a fresh Node namespace per test and delete only that namespace."""

    def setUp(self):
        url = os.getenv("LIGHTHOUSE_TEST_REDIS_URL")
        if not url:
            self.skipTest("Set LIGHTHOUSE_TEST_REDIS_URL to disposable Redis")
        self.client = Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
        self.addCleanup(self.client.close)
        self.presence = RedisRuntimePresence(self.client, uuid4())
        self.addCleanup(self.presence.reset)
        now = datetime.now(UTC)
        self.now = now.replace(microsecond=now.microsecond // 1000 * 1000)
        self.runtime, self.credential = uuid4(), uuid4()

    def session(self, *, token=None, expires=None):
        return RuntimeSession(self.runtime, self.credential, token or uuid4().hex,
                              expires or self.now + timedelta(seconds=60))

    def test_replacement_expiry_and_disconnect_use_the_exact_current_token(self):
        old, new = self.session(), self.session()
        self.presence.replace_session(old)
        self.presence.replace_session(new)
        self.assertIsNone(self.presence.get_session(old.token))
        self.presence.remove_session(old.token)
        self.assertEqual(self.presence.get_session(new.token).token, new.token)
        shortened = self.presence.renew_session(new.token, self.now + timedelta(seconds=10))
        self.assertEqual(shortened.expires_datetime, new.expires_datetime)
        extended = self.presence.renew_session(new.token, self.now + timedelta(seconds=90))
        self.assertGreater(extended.expires_datetime, shortened.expires_datetime)
        disconnecting = self.presence.mark_disconnecting(new.token)
        self.assertEqual(disconnecting.connection_state, ConnectionState.DISCONNECTING)
        self.assertEqual(disconnecting.expires_datetime, extended.expires_datetime)
        # Expiry is evaluated by Redis itself without a sleep or a fake clock.
        expired = self.session(expires=self.now - timedelta(seconds=1))
        self.presence.replace_session(expired)
        self.assertIsNone(self.presence.get_session(expired.token))
        self.assertIsNone(self.presence.get_session(new.token))

    def test_observation_compare_preserves_microseconds_and_session_ownership(self):
        old, new = self.session(), self.session()
        self.presence.replace_session(old)
        idle = RuntimeObservation(self.runtime, OperationalState.IDLE, self.now, ObservationSource.HOST_OBSERVED)
        older = RuntimeObservation(self.runtime, OperationalState.BUSY, self.now-timedelta(microseconds=1),
                                   ObservationSource.RUNTIME_REPORTED)
        self.assertTrue(self.presence.put_observation(old.token, idle))
        self.assertTrue(self.presence.put_observation(old.token, older))
        self.assertEqual(self.presence.observation_snapshot(self.runtime, self.credential).observation, idle)
        self.presence.replace_session(new)
        self.assertFalse(self.presence.put_observation(old.token, older))
        retained = self.presence.observation_snapshot(self.runtime, self.credential)
        self.assertFalse(retained.from_current_session)
        self.assertEqual(retained.state_at(self.now), OperationalState.UNKNOWN)
        self.assertTrue(self.presence.put_observation(new.token, older))
        current = self.presence.observation_snapshot(self.runtime, self.credential)
        self.assertTrue(current.from_current_session)
        self.assertEqual(current.observation, older)
        self.assertEqual(current.state_at(self.now), OperationalState.BUSY)
        self.assertEqual(current.state_at(self.now+timedelta(seconds=61)), OperationalState.UNKNOWN)

    def test_targeted_cleanup_removes_challenges_without_touching_other_runtimes(self):
        session = self.session()
        self.presence.replace_session(session)
        challenges = [RuntimeChallenge(uuid4(), self.runtime, self.credential, b"synthetic", self.now+timedelta(seconds=30))
                      for _ in range(2)]
        other = RuntimeChallenge(uuid4(), uuid4(), uuid4(), b"other", self.now+timedelta(seconds=30))
        for challenge in (*challenges, other):
            self.presence.put_challenge(challenge)
        self.presence.clear_runtime(self.runtime)
        self.assertIsNone(self.presence.get_session(session.token))
        for challenge in challenges:
            self.assertIsNone(self.presence.take_challenge(challenge.uid))
        self.assertEqual(self.presence.take_challenge(other.uid), other)
        self.assertIsNone(self.presence.take_challenge(other.uid))

"""Store Node-scoped, expiring challenges and current Sessions in Redis."""

from base64 import b64decode, b64encode
from datetime import UTC, datetime
from hashlib import sha256
import json
from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.registry import NodeUnavailableError
from src.backend.domain.errors.runtime_participation import ObservationUnavailableError
from src.backend.domain.runtime_observation import ObservationSource, OperationalState, RuntimeObservation, RuntimeObservationSnapshot
from src.backend.domain.runtime_participation import ConnectionState, RuntimeChallenge, RuntimeSession


_REPLACE = """
local prior = redis.call('HGET', KEYS[1], 'digest')
if prior then redis.call('DEL', ARGV[1] .. prior) end
redis.call('HSET', KEYS[1], 'digest', ARGV[2], 'credential', ARGV[3],
    'expires', ARGV[4], 'state', 'CONNECTED')
redis.call('PEXPIREAT', KEYS[1], ARGV[4])
redis.call('SET', KEYS[2], ARGV[5], 'PXAT', ARGV[4])
"""

_SAVE_CHALLENGE = """
if not redis.call('SET', KEYS[1], ARGV[1], 'NX', 'PXAT', ARGV[2]) then return false end
redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', ARGV[3])
redis.call('ZADD', KEYS[2], ARGV[2], KEYS[1])
local latest = redis.call('ZREVRANGE', KEYS[2], 0, 0, 'WITHSCORES')
redis.call('PEXPIREAT', KEYS[2], latest[2])
return true
"""

_CLEAR_RUNTIME = """
local digest = redis.call('HGET', KEYS[1], 'digest')
if digest then redis.call('DEL', ARGV[1] .. digest) end
redis.call('DEL', KEYS[1])
for _, key in ipairs(redis.call('ZRANGE', KEYS[2], 0, -1)) do
    redis.call('DEL', key)
end
redis.call('DEL', KEYS[2])
"""

_CURRENT = """
local runtime = redis.call('GET', KEYS[1])
if not runtime then return false end
local key = ARGV[1] .. runtime
if redis.call('HGET', key, 'digest') ~= ARGV[2] then return false end
if ARGV[3] == 'remove' then
    redis.call('DEL', key, KEYS[1])
    return false
end
local expires = redis.call('HGET', key, 'expires')
if ARGV[3] == 'renew' and tonumber(ARGV[4]) > tonumber(expires) then
    expires = ARGV[4]
    redis.call('HSET', key, 'expires', expires)
    redis.call('PEXPIREAT', key, expires)
    redis.call('PEXPIREAT', KEYS[1], expires)
elseif ARGV[3] == 'disconnect' then
    redis.call('HSET', key, 'state', 'DISCONNECTING')
end
return {runtime, redis.call('HGET', key, 'credential'), expires, redis.call('HGET', key, 'state')}
"""


_PUT_OBSERVATION = """
if redis.call('HGET', KEYS[1], 'digest') ~= ARGV[1] or redis.call('GET', KEYS[2]) ~= ARGV[2] then
    return 0
end
local prior = redis.call('HMGET', KEYS[3], 'digest', 'observed')
-- Fixed UTC ISO timestamps preserve native microsecond order without Lua float conversion.
if prior[1] == ARGV[1] and prior[2] and prior[2] >= ARGV[3] then return 1 end
redis.call('HSET', KEYS[3], 'digest', ARGV[1], 'observed', ARGV[3], 'state', ARGV[4], 'source', ARGV[5])
return 1
"""

_OBSERVATION_SNAPSHOT = """
local slot = redis.call('HMGET', KEYS[1], 'digest', 'credential', 'state')
local observation = redis.call('HMGET', KEYS[2], 'digest', 'observed', 'state', 'source')
local state, current = 'DISCONNECTED', 0
if slot[1] and slot[2] == ARGV[1] and redis.call('GET', ARGV[2] .. slot[1]) == ARGV[3] then
    state = slot[3]
    if observation[1] == slot[1] then current = 1 end
end
return {state, current, observation[2] or '', observation[3] or '', observation[4] or ''}
"""


class RedisRuntimePresence:
    """Use the shared Redis pool without moving authority out of PostgreSQL."""

    def __init__(self, client: Redis, node_uid: UUID) -> None:
        """Define this Node's exclusively transient namespace and no other keys."""
        self._client = client
        self._prefix = f"lighthouse:presence:v1:{node_uid}:"
        self._runtime_prefix = self._prefix + "runtime:"
        self._token_prefix = self._prefix + "token:"

    def check_ready(self) -> None:
        """Verify actual Redis responsiveness."""
        if not self._request(self._client.ping):
            raise NodeUnavailableError(error_messages.REDIS_PRESENCE_UNAVAILABLE)

    def reset(self) -> None:
        """Remove only this Node's stale presence before interface admission."""
        try:
            # SCAN while deleting is safe here: only this Node owns this prefix
            # and it admits no Runtime work until explicit reconciliation succeeds.
            for key in self._client.scan_iter(match=self._prefix + "*", count=128):
                self._client.delete(key)
        except RedisError:
            raise NodeUnavailableError(error_messages.REDIS_PRESENCE_RECONCILIATION_FAILED) from None

    def put_challenge(self, challenge: RuntimeChallenge) -> None:
        """Store exact bytes until expiry without establishing authority."""
        payload = json.dumps((
            str(challenge.runtime_uid), str(challenge.credential_uid),
            b64encode(challenge.payload).decode("ascii"), _milliseconds(challenge.expires_datetime),
        ), separators=(",", ":"))
        inserted = self._request(
            self._client.eval, _SAVE_CHALLENGE, 2, self._prefix + f"challenge:{challenge.uid}",
            self._challenge_index(challenge.runtime_uid), payload, _milliseconds(challenge.expires_datetime),
            _milliseconds(datetime.now(UTC)),
        )
        if not inserted:
            raise NodeUnavailableError(error_messages.CHALLENGE_COULD_NOT_BE_STORED)

    def take_challenge(self, challenge_uid: UUID) -> RuntimeChallenge | None:
        """Consume the challenge atomically, whether or not the proof matches."""
        raw = self._request(self._client.getdel, self._prefix + f"challenge:{challenge_uid}")
        if raw is None:
            return None
        try:
            runtime, credential, payload, expiry = json.loads(raw)
            return RuntimeChallenge(challenge_uid, UUID(runtime), UUID(credential),
                                    b64decode(payload, validate=True), _instant(expiry))
        except (TypeError, ValueError, OverflowError):
            raise NodeUnavailableError(error_messages.REDIS_CHALLENGE_STATE_IS_INVALID) from None

    def _challenge_index(self, runtime_uid: UUID) -> str:
        """Name this Runtime's expiring index of its own challenge keys."""
        return self._prefix + f"runtime-challenges:{runtime_uid}"

    def clear_runtime(self, runtime_uid: UUID) -> None:
        """Atomically remove this Runtime's current Session and indexed challenges.

        Node holds the shared authentication guard and has checked the exact
        suspended transition before calling this Redis operation.
        """
        self._request(self._client.eval, _CLEAR_RUNTIME, 2, self._runtime_prefix + str(runtime_uid),
                      self._challenge_index(runtime_uid), self._token_prefix)

    def replace_session(self, session: RuntimeSession) -> None:
        """Replace the single current token and expire both indexes together."""
        digest = _digest(session.token)
        self._request(self._client.eval, _REPLACE, 2, self._runtime_prefix + str(session.runtime_uid),
                      self._token_prefix + digest, self._token_prefix, digest,
                      str(session.credential_uid), _milliseconds(session.expires_datetime), str(session.runtime_uid))

    def get_session(self, token: str) -> RuntimeSession | None:
        """Resolve only a token that remains the matching current Session."""
        return self._current(token, "get")

    def renew_session(self, token: str, expires: datetime) -> RuntimeSession | None:
        """Extend only the exact token, without shortening a concurrent renewal."""
        return self._current(token, "renew", _milliseconds(expires))

    def mark_disconnecting(self, token: str) -> RuntimeSession | None:
        """Update current connection evidence without touching its expiry."""
        return self._current(token, "disconnect")

    def remove_session(self, token: str) -> None:
        """Discard this token only if it still owns the Runtime's current slot."""
        self._current(token, "remove")

    def _observation_key(self, runtime_uid: UUID) -> str:
        """Keep one latest diagnostic per Runtime in the transient Node namespace."""
        return self._prefix + f"observation:{runtime_uid}"

    def put_observation(self, token: str, observation: RuntimeObservation) -> bool:
        """Compare exact Session and full-precision stamp in one Redis operation."""
        runtime_uid = str(observation.runtime_uid)
        digest = _digest(token)
        try:
            return bool(self._client.eval(
                _PUT_OBSERVATION, 3, self._runtime_prefix + runtime_uid, self._token_prefix + digest,
                self._observation_key(observation.runtime_uid), digest, runtime_uid,
                observation.observed_datetime.isoformat(timespec="microseconds"),
                observation.state.value, observation.source.value,
            ))
        except RedisError:
            raise ObservationUnavailableError(error_messages.RUNTIME_OBSERVATION_COULD_NOT_BE_STORED) from None

    def observation_snapshot(self, runtime_uid: UUID, credential_uid: UUID | None) -> RuntimeObservationSnapshot:
        """Relate one retained diagnostic to the current eligible token without returning its digest."""
        try:
            state, current, observed, operation, source = self._client.eval(
                _OBSERVATION_SNAPSHOT, 2, self._runtime_prefix + str(runtime_uid),
                self._observation_key(runtime_uid), str(credential_uid) if credential_uid is not None else "",
                self._token_prefix, str(runtime_uid),
            )
            observation = (RuntimeObservation(runtime_uid, OperationalState(operation.decode("ascii")),
                datetime.fromisoformat(observed.decode("ascii")), ObservationSource(source.decode("ascii")))
                if observed else None)
            if observed or not (operation or source):
                return RuntimeObservationSnapshot(observation, ConnectionState(state.decode("ascii")), bool(current))
            raise ValueError(error_messages.INCOMPLETE_OBSERVATION)
        except (RedisError, AttributeError, TypeError, ValueError, OverflowError):
            raise ObservationUnavailableError(error_messages.RUNTIME_OBSERVATION_IS_UNVERIFIABLE) from None

    def _current(self, token: str, action: str, expiry: int = 0) -> RuntimeSession | None:
        """Run the compare/action atomically and reconstruct detached native values."""
        digest = _digest(token)
        raw = self._request(self._client.eval, _CURRENT, 1, self._token_prefix + digest,
                            self._runtime_prefix, digest, action, expiry)
        if raw is None:
            return None
        try:
            runtime, credential, expires, state = (value.decode("ascii") for value in raw)
            return RuntimeSession(UUID(runtime), UUID(credential), token, _instant(expires), ConnectionState(state))
        except (AttributeError, UnicodeError, TypeError, ValueError, OverflowError):
            raise NodeUnavailableError(error_messages.REDIS_SESSION_STATE_IS_INVALID) from None

    @staticmethod
    def _request(method, *args, **kwargs):
        """Turn operational failures into sanitized unavailability, never absence."""
        try:
            return method(*args, **kwargs)
        except RedisError:
            raise NodeUnavailableError(error_messages.REDIS_PRESENCE_UNAVAILABLE) from None


def _digest(token: str) -> str:
    """Keep opaque session tokens out of Redis keys and stored values."""
    return sha256(token.encode()).hexdigest()


def _milliseconds(value: datetime) -> int:
    """Convert a UTC deadline into the Redis absolute expiration timestamp."""
    return int(value.timestamp() * 1000)


def _instant(value: str | int) -> datetime:
    """Read Redis epoch milliseconds as an aware application timestamp."""
    return datetime.fromtimestamp(int(value) / 1000, UTC)

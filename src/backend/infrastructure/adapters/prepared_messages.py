"""Own bounded, private prepared Message values for one host execution scope."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from time import monotonic
from uuid import UUID

from src.backend.domain.errors import messages as error_messages


@dataclass(slots=True)
class _Candidate:
    """One immutable payload with expiry and serialized Submit state."""
    payload: bytes
    expires: float
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    uncertain: bool = False


class PreparedMessages:
    """Store exact immutable bytes with no persistence or Node authority."""

    def __init__(self, *, clock: Callable[[], float] = monotonic):
        """Start an empty scope using a monotonic expiry clock."""
        self._clock = clock
        self._entries: dict[str, _Candidate] = {}
        self._closed = False

    def __enter__(self):
        """Return this scope for use within a managed lifetime."""
        return self

    def __exit__(self, *_):
        """Invalidate outstanding references when the scope exits."""
        self.close()

    def close(self) -> None:
        """Invalidate all references without treating prior dispatch as refusal."""
        self._closed = True
        self._entries.clear()

    def _prune(self) -> None:
        """Expire at the original deadline; no use renews a candidate."""
        now = self._clock()
        self._entries = {uid: candidate for uid, candidate in self._entries.items()
                         if now < candidate.expires}

    def remember(self, uid: str, payload: bytes) -> None:
        """Retain only a successful candidate that fits the bounded scope."""
        try:
            if not isinstance(uid, str) or str(UUID(uid)) != uid:
                return
        except ValueError:
            return
        self._prune()
        if (self._closed or uid in self._entries or len(self._entries) >= 16
                or len(payload) + sum(len(value.payload) for value in self._entries.values()) > 256 * 1024):
            return
        self._entries[uid] = _Candidate(bytes(payload), self._clock() + 300)

    def lookup(self, uid: str) -> bytes | None:
        """Read an immutable copy in the serial LM Studio tool loop."""
        self._prune()
        entry = self._entries.get(uid) if isinstance(uid, str) else None
        return entry.payload if entry is not None else None

    async def submit(self, uid, dispatch, *, current):
        """Dispatch an exact reference, preserving earlier uncertainty on denial."""
        self._prune()
        entry = self._entries.get(uid) if isinstance(uid, str) else None
        if entry is None:
            return {"error": error_messages.COMM_NOT_FOUND}
        async with entry.lock:
            def active():
                return (current() is self and self._entries.get(uid) is entry and self._clock() < entry.expires)

            if not active():
                return {"error": error_messages.COMM_NOT_FOUND}
            try:
                result = await dispatch(entry.payload)
            except asyncio.CancelledError:
                if active():
                    entry.uncertain = True
                raise
            if not isinstance(result, dict):
                if active():
                    entry.uncertain = False
                return result
            uncertain = entry.uncertain or result.get("outcome_unknown") is True
            if active():
                entry.uncertain = uncertain
            if uncertain:
                return {"error": error_messages.COMM_UNCONFIRMED, "outcome_unknown": True}
            return result

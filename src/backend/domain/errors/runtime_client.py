"""Report bounded client failures without private wire or journal contents."""


class RuntimeClientProtocolError(Exception):
    """Local preparation or received Runtime data violates the exact protocol."""


class RuntimeTransportUnconfirmedError(Exception):
    """Transport could not confirm the result; a remote mutation may still commit."""


class RuntimePresenceRateLimitedError(RuntimeTransportUnconfirmedError):
    """A bounded presence request was rate limited; its journal remains authoritative."""


class RuntimeJournalHeldError(Exception):
    """The exact protected journal is unavailable, ambiguous, stale, or corrupt."""

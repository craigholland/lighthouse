"""Own sanitized Runtime authentication and Session rejection."""


class RuntimeAccessDeniedError(Exception):
    """Current credentials, challenge, Session or eligibility cannot authorize access."""


class ObservationInvariantError(ValueError):
    """An operational observation violates its native evidence contract."""


class ObservationUnavailableError(RuntimeError):
    """Observation storage failed without invalidating otherwise healthy Sessions."""

"""Own sanitized Runtime authentication and Session rejection."""


class RuntimeAccessDeniedError(Exception):
    """Current credentials, challenge, Session or eligibility cannot authorize access."""

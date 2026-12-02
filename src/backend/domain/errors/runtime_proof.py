"""Define a sanitized rejection at the Runtime proof boundary."""


class RuntimeProofError(ValueError):
    """The wire request or its cryptographic proof does not match the fixed profile.

    Never add signature inputs, reusable secrets or arbitrary caller fields to
    this failure. The error makes no claim about application eligibility.
    """

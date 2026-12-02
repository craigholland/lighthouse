"""Sanitized application errors for Owner recovery admission."""


class OwnerRecoveryRequiredError(Exception):
    """Signal that Owner administration is locked by the restoration gate."""

    def __init__(self) -> None:
        """Expose a fixed message without including underlying evidence."""
        super().__init__("Owner administration requires recovery.")

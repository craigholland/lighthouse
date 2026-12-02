"""Sanitized application errors for Owner recovery admission."""


class OwnerRecoveryRequiredError(Exception):
    """Signal that Owner administration is locked by the restoration gate."""

    def __init__(self) -> None:
        """Expose a fixed message without including underlying evidence."""
        super().__init__("Owner administration requires recovery.")



class OwnerAuthorizationError(Exception):
    """Signal invalid or stale Owner authority without revealing which check failed."""

    def __init__(self) -> None:
        """Expose only the fixed denial message."""
        super().__init__("Valid Owner authorization is required.")



class OwnerHeldOperationError(Exception):
    """Require reconciliation rather than running an admitted operation again."""

    def __init__(self) -> None:
        """Expose a fixed response without an unverified success claim."""
        super().__init__("Owner operation is held for reconciliation.")

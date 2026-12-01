"""Define the application failure for unavailable or unconfirmed persistence."""


class PersistenceError(Exception):
    """A database operation failed without establishing absence or success.

    Attributes:
        outcome_unknown: A commit was attempted and its acknowledgement failed.

    This contains no SQL, connection URL or driver exception. Recovery must read
    authoritative state through a fresh transaction before repeating a mutation.
    """

    def __init__(self, *, outcome_unknown: bool = False):
        """Retain commit uncertainty without exposing infrastructure diagnostics."""
        super().__init__("Persistence could not be confirmed")
        self.outcome_unknown = outcome_unknown

"""Define the application failure for unavailable or unconfirmed persistence."""

from src.backend.domain.errors import messages as error_messages


class PersistenceError(Exception):
    """A database operation failed without establishing absence or success.

    Attributes:
        outcome_unknown: A commit was attempted and its acknowledgement failed.
        requires_reconciliation: Authority may be unavailable or transient Node
            state may need explicit recovery. Infrastructure may clear it only
            after a recognized statement failure with confirmed rollback/cleanup
            and no dependency-loss evidence; mutation uncertainty is independent.

    This contains no SQL, connection URL or driver exception. Recovery must read
    authoritative state through a fresh transaction before repeating a mutation.
    """

    def __init__(self, *, outcome_unknown: bool = False, requires_reconciliation: bool = True):
        """Retain commit uncertainty without exposing infrastructure diagnostics."""
        super().__init__(error_messages.PERSISTENCE_UNCONFIRMED)
        self.outcome_unknown = outcome_unknown
        self.requires_reconciliation = requires_reconciliation or outcome_unknown

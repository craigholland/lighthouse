"""Define the small transaction boundary consumed by application services."""

from contextlib import AbstractContextManager
from typing import Protocol


class TransactionManager(Protocol):
    """Coordinate explicitly injected repositories within one worker's workflow.

    Repositories and this capability must share the same concrete session, supplied
    by outer composition. An outer scope commits on success and rolls back on any
    failure. Nested scopes join that transaction; an inner failure makes the outer
    scope rollback-only even if caught. No savepoints or implicit retries exist.
    Separate scopes release database resources before external provider/store I/O.
    """

    def transaction(self, *, read_only: bool = False) -> AbstractContextManager[None]:
        """Enter an atomic boundary without exposing sessions or persistence records.

        Raises:
            PersistenceError: Database work/commit fails; commit may be unconfirmed.
            RuntimeError: Cross-worker use or a caught nested failure prevents commit.

        read_only constrains an outer scope to database reads. Nested reads may join
        a write scope; a write scope cannot join a read-only scope. Successful outer
        exit confirms commit. The caller owns business sequencing;
        this capability does not include external services in the transaction.
        """
        ...

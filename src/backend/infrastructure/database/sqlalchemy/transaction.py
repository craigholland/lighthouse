"""Implement the application boundary using one explicitly injected Session."""

from contextlib import contextmanager
import threading

from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.persistence import PersistenceError


class StatementFailureCandidate(PersistenceError):
    """Internal sanitized evidence; it still requires reconciliation until cleanup."""


def is_statement_failure(error: BaseException) -> bool:
    """Recognize a PostgreSQL statement rejection without inferring rollback."""
    return (isinstance(error, DBAPIError) and not error.connection_invalidated
            and getattr(error.orig, "sqlstate", None) in {"55P03", "57014"})


class SessionTransactions:
    """Join nested service scopes and release connections before external I/O.

    One request/workflow owns this manager and its Session on one worker. Repositories
    receive that same Session explicitly. There is no global/current-session lookup.
    Nested scopes do not commit; caught inner failures force an outer rollback.
    """

    def __init__(self, session: Session):
        """Retain the composing worker's session without acquiring a connection."""
        self._session = session
        self._thread = threading.get_ident()
        self._depth = 0
        self._failed = False
        self._read_only = False

    @contextmanager
    def transaction(self, *, read_only: bool = False):
        """Own outer commit/rollback/closure; join nested scopes on the same worker.

        Raises:
            PersistenceError: SQLAlchemy work or commit fails with sanitized context.
            RuntimeError: Cross-thread use, unmanaged transaction or rollback-only exit.

        Commit acknowledgement failure remains uncertain even after rollback. No
        automatic retry occurs. Session closure returns its connection to the pool.
        """
        if threading.get_ident() != self._thread:
            raise RuntimeError(error_messages.TXN_WORKER_MISMATCH)
        if self._depth:
            if self._read_only and not read_only:
                self._failed = True
                raise RuntimeError(error_messages.TXN_READ_ONLY)
            self._depth += 1
            try:
                yield
            except BaseException:
                self._failed = True
                raise
            finally:
                self._depth -= 1
            return
        if self._session.in_transaction():
            raise RuntimeError(error_messages.DB_TXN_UNMANAGED)
        self._depth = 1
        self._failed = False
        self._read_only = read_only
        application_statement = False
        committing = False
        try:
            self._session.begin()
            if read_only:
                self._session.execute(text("SET TRANSACTION READ ONLY"))
            application_statement = True
            yield
            application_statement = False
            if self._failed:
                raise RuntimeError(error_messages.TXN_ROLLBACK_REQUIRED)
            committing = True
            self._session.commit()
        except BaseException as error:
            try:
                self._session.rollback()
            except SQLAlchemyError:
                raise PersistenceError(outcome_unknown=committing) from None
            if isinstance(error, (SQLAlchemyError, StatementFailureCandidate)):
                statement_only = application_statement and (
                    isinstance(error, StatementFailureCandidate) or is_statement_failure(error)
                )
                # The final close can still replace this classification with a
                # conservative error if cleanup fails before the caller sees it.
                raise PersistenceError(outcome_unknown=committing, requires_reconciliation=not statement_only) from None
            raise
        finally:
            self._depth = 0
            self._failed = False
            self._read_only = False
            self.close()

    def close(self) -> None:
        """Release/reset this worker's Session without leaking SQLAlchemy close failures."""
        try:
            self._session.close()
        except SQLAlchemyError:
            raise PersistenceError(outcome_unknown=True) from None

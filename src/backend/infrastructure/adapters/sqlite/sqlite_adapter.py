"""Own SQLite connectivity and transaction mechanics without domain/schema policy.

Callers construct repositories explicitly and keep each connection on its owning
thread. Read-only access prioritizes non-modification over universal availability.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from os import PathLike
from pathlib import Path


class SQLiteAdapter:
    """Own one synchronous SQLite connection and non-nested transaction scopes.

    Writable callers choose deliberate schema provisioning through repositories.
    Strict read-only mode uses an existing-file URI and EXCLUSIVE locking to avoid
    WAL sidecar writes; unsupported/contended reads fail rather than use a stale
    immutable-file fallback. No pooling, cross-thread sharing or schema ownership
    belongs here. The caller closes the adapter, including failed composition.
    """

    def __init__(self, database: str | PathLike[str], *, read_only: bool = False, existing_only: bool = False) -> None:
        """Open the selected connection immediately, without creating application tables.

        Args:
            database: File/path-like location, or :memory: for ordinary writable use.
            read_only: Require an existing file with mode=ro and strict read safeguards.
            existing_only: In writable mode use mode=rw, rejecting a missing file.

        Raises:
            ValueError: A file-only mode selects :memory:.
            sqlite3.Error: Opening, read-only locking or foreign-key setup fails.

        Writable defaults may create a file. read_only takes precedence over
        existing_only. Foreign keys are enabled/verified outside a transaction,
        before autocommit=False opens the normal deferred transaction. Setting the
        PRAGMA inside that transaction would silently do nothing. These are
        connection-local settings, without schema or journal changes. The connection
        must be used/closed on its creating thread.
        """
        if read_only:
            if str(database) == ":memory:":
                raise ValueError("Read-only access requires an existing database file")
            uri = Path(database).resolve().as_uri() + "?mode=ro"
            self._connection = sqlite3.connect(uri, uri=True, autocommit=True)
        elif existing_only:
            if str(database) == ":memory:":
                raise ValueError("Existing-only access requires an existing database file")
            self._connection = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=rw", uri=True, autocommit=True)
        else:
            self._connection = sqlite3.connect(database, autocommit=True)
        try:
            if read_only:
                # Preserve strict non-modifying WAL behavior before the first read.
                self._connection.execute("PRAGMA locking_mode=EXCLUSIVE")
            self._connection.execute("PRAGMA foreign_keys=ON")
            if self._connection.execute("PRAGMA foreign_keys").fetchone() != (1,):
                raise sqlite3.OperationalError("SQLite foreign-key enforcement is unavailable")
            self._connection.autocommit = False
        except BaseException:
            self._connection.close()
            raise
        self._transaction_active = False

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield the owned connection, committing success and rolling back failures.

        Yields:
            The same thread-owned connection for one non-nested operation.

        Raises:
            RuntimeError: Another transaction scope is active on this adapter.
            sqlite3.Error: A body operation or commit/rollback fails.

        Do not retain, close, commit or roll back the connection inside this scope.
        The active-scope flag is reset even on failure; no cross-operation service
        transaction or concurrent access guarantee is provided.
        """
        if self._transaction_active:
            raise RuntimeError("Nested SQLite transactions are not supported")
        self._transaction_active = True
        try:
            with self._connection:
                yield self._connection
        finally:
            self._transaction_active = False

    def close(self) -> None:
        """Release the connection and discard uncommitted work on its owning thread.

        The composing caller must invoke this even if repository initialization fails.
        Closing does not create schema, checkpoint WAL or repair a database.
        """
        self._connection.close()

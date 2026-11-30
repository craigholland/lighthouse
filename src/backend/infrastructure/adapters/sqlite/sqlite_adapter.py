"""Shared SQLite connection ownership and transaction mechanics."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from os import PathLike
from pathlib import Path


class SQLiteAdapter:
    def __init__(self, database: str | PathLike[str], *, read_only: bool = False, existing_only: bool = False) -> None:
        if read_only:
            if str(database) == ":memory:":
                raise ValueError("Read-only access requires an existing database file")
            uri = Path(database).resolve().as_uri() + "?mode=ro"
            self._connection = sqlite3.connect(uri, uri=True, autocommit=False)
            try:
                # Set before the first database read. WAL's normal locking mode
                # can create/write sidecars even with mode=ro. Exclusive mode
                # avoids the shared-memory wal-index; fail rather than create
                # files or silently ignore committed WAL content.
                self._connection.execute("PRAGMA locking_mode=EXCLUSIVE")
            except BaseException:
                self._connection.close()
                raise
        elif existing_only:
            if str(database) == ":memory:":
                raise ValueError("Existing-only access requires an existing database file")
            self._connection = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=rw", uri=True, autocommit=False)
        else:
            self._connection = sqlite3.connect(database, autocommit=False)
        self._transaction_active = False

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield the owned connection; commit on success, roll back on failure.

        Scopes cannot be nested. Do not retain, commit, roll back, or close the
        connection yourself; its lifecycle remains owned by this adapter.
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
        """Release the connection, rolling back any uncommitted work."""
        self._connection.close()

"""Shared SQLite connection ownership and transaction mechanics."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from os import PathLike


class SQLiteAdapter:
    def __init__(self, database: str | PathLike[str]) -> None:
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

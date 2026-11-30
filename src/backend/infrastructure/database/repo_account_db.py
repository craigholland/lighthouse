"""Implement RepoAccountRepository through account-specific SQLite SQL and mapping."""

import sqlite3
from uuid import UUID

from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter


class RepoAccountDB:
    """Persist repository-owner metadata without managing access or credentials.

    SQLite enforces unique local/numeric GitHub identities and canonical account
    type choices. Calls use the injected adapter's individual transactions; the
    outer caller owns connection setup, thread affinity and cleanup. The projects
    table and authorization bindings are separate owners.
    """

    def __init__(self, adapter: SQLiteAdapter, *, initialize_schema: bool = True) -> None:
        """Retain the adapter and optionally create the account table deliberately.

        Args:
            adapter: Caller-owned open SQLite adapter.
            initialize_schema: Provision with CREATE TABLE IF NOT EXISTS when true;
                strict metadata routes pass False.

        This does not seed accounts, alter Projects or migrate an incompatible schema.
        Provisioning/storage failures propagate to the composing caller.
        """
        self._adapter = adapter
        if initialize_schema:
            with adapter.transaction() as connection:
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS repo_accounts (
                        uid TEXT PRIMARY KEY NOT NULL,
                        github_id INTEGER NOT NULL UNIQUE,
                        login TEXT NOT NULL,
                        account_type TEXT NOT NULL
                            CHECK (account_type IN ('user', 'organization')),
                        label TEXT NOT NULL DEFAULT ''
                    )"""
                )

    def add(self, account: RepoAccount) -> None:
        """Insert native metadata without replacing an existing local or GitHub identity.

        Raises:
            sqlite3.IntegrityError: A uniqueness or account-type constraint fails.
            OverflowError: A Python GitHub integer exceeds SQLite's supported range.

        Parameterized text is data, not SQL. The operation owns one commit/rollback.
        """
        with self._adapter.transaction() as connection:
            connection.execute(
                "INSERT INTO repo_accounts (uid, github_id, login, account_type, label) VALUES (?, ?, ?, ?, ?)",
                (str(account.uid), account.github_id, account.login, account.account_type, account.label),
            )

    def get(self, repo_account_uid: UUID) -> RepoAccount | None:
        """Return native metadata by local UUID, or None when the row is absent.

        Mapping/SQLite failures propagate. Stored metadata never establishes active
        authorization, and reading performs no provider lookup.
        """
        with self._adapter.transaction() as connection:
            row = connection.execute(
                "SELECT uid, github_id, login, account_type, label FROM repo_accounts WHERE uid = ?",
                (str(repo_account_uid),),
            ).fetchone()
        return None if row is None else _to_account(row)

    def list(self) -> tuple[RepoAccount, ...]:
        """Read all account metadata as a tuple with no SQL ordering guarantee.

        Failed storage or malformed UUIDs raise instead of producing an empty/partial
        result. No authorization or account-discovery inference is made.
        """
        with self._adapter.transaction() as connection:
            rows = connection.execute(
                "SELECT uid, github_id, login, account_type, label FROM repo_accounts"
            ).fetchall()
        return tuple(_to_account(row) for row in rows)


def _to_account(row: tuple[str, int, str, str, str]) -> RepoAccount:
    """Convert a stored account row, preserving metadata for service validation.

    Raises:
        sqlite3.DataError: The local stored UUID cannot be reconstructed.

    Other columns pass unchanged to the native dataclass, which does not itself
    coerce or enforce its annotations.
    """
    try:
        repo_account_uid = UUID(row[0])
        if str(repo_account_uid) != row[0]:
            raise ValueError("Stored UUID text is not canonical")
    except (ValueError, TypeError, AttributeError) as error:
        raise sqlite3.DataError("Stored Repo Account UUID is invalid") from error
    return RepoAccount(
        uid=repo_account_uid, github_id=row[1], login=row[2], account_type=row[3], label=row[4]
    )

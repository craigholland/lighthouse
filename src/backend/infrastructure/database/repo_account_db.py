"""Repo Account SQL and domain mapping through the shared SQLiteAdapter."""

import sqlite3
from uuid import UUID

from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter


class RepoAccountDB:
    def __init__(self, adapter: SQLiteAdapter, *, initialize_schema: bool = True) -> None:
        self._adapter = adapter
        if initialize_schema:
            with adapter.transaction() as connection:
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS repo_accounts (
                        id TEXT PRIMARY KEY,
                        github_id INTEGER NOT NULL UNIQUE,
                        login TEXT NOT NULL,
                        account_type TEXT NOT NULL
                            CHECK (account_type IN ('user', 'organization')),
                        label TEXT NOT NULL DEFAULT ''
                    )"""
                )

    def add(self, account: RepoAccount) -> None:
        with self._adapter.transaction() as connection:
            connection.execute(
                "INSERT INTO repo_accounts (id, github_id, login, account_type, label) VALUES (?, ?, ?, ?, ?)",
                (str(account.id), account.github_id, account.login, account.account_type, account.label),
            )

    def get(self, account_id: UUID) -> RepoAccount | None:
        with self._adapter.transaction() as connection:
            row = connection.execute(
                "SELECT id, github_id, login, account_type, label FROM repo_accounts WHERE id = ?",
                (str(account_id),),
            ).fetchone()
        return None if row is None else _to_account(row)

    def list(self) -> tuple[RepoAccount, ...]:
        with self._adapter.transaction() as connection:
            rows = connection.execute(
                "SELECT id, github_id, login, account_type, label FROM repo_accounts"
            ).fetchall()
        return tuple(_to_account(row) for row in rows)


def _to_account(row: tuple[str, int, str, str, str]) -> RepoAccount:
    try:
        account_id = UUID(row[0])
    except (ValueError, TypeError, AttributeError) as error:
        raise sqlite3.DataError("Stored Repo Account UUID is invalid") from error
    return RepoAccount(
        id=account_id, github_id=row[1], login=row[2], account_type=row[3], label=row[4]
    )

"""Non-secret association and refresh claims; no tokens or implicit migrations."""

import sqlite3
from uuid import UUID

from src.backend.domain.github.authorization import AuthorizationBinding
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter


class GithubAuthorizationDB:
    def __init__(self, adapter: SQLiteAdapter, *, initialize_schema: bool = True):
        self._adapter = adapter
        if initialize_schema:
            with adapter.transaction() as connection:
                connection.execute("SELECT id FROM repo_accounts LIMIT 0")
                connection.execute("""CREATE TABLE IF NOT EXISTS repo_account_authorizations (
                    account_id TEXT PRIMARY KEY REFERENCES repo_accounts(id),
                    github_user_id INTEGER NOT NULL,
                    github_app_id INTEGER NOT NULL,
                    installation_id INTEGER NOT NULL,
                    client_id TEXT NOT NULL,
                    credential_key TEXT NOT NULL UNIQUE,
                    authorized_at REAL NOT NULL,
                    refresh_state TEXT NOT NULL DEFAULT 'ready'
                        CHECK (refresh_state IN ('ready', 'refreshing', 'attention'))
                )""")

    def get(self, account_id: UUID) -> AuthorizationBinding | None:
        with self._adapter.transaction() as connection:
            row = connection.execute("SELECT account_id, github_user_id, github_app_id, installation_id, client_id, credential_key, authorized_at, refresh_state FROM repo_account_authorizations WHERE account_id = ?", (str(account_id),)).fetchone()
        if row is None:
            return None
        try:
            if any(type(row[index]) is not int or row[index] <= 0 for index in (1, 2, 3)) or not isinstance(row[4], str) or not row[4] or row[7] not in ("ready", "refreshing", "attention") or type(row[6]) not in (int, float) or row[6] <= 0:
                raise ValueError
            account_id, key = UUID(row[0]), str(UUID(row[5]))
            if key != row[5]:
                raise ValueError
            return AuthorizationBinding(account_id, *row[1:5], key, row[6], row[7])
        except (ValueError, TypeError, AttributeError):
            raise sqlite3.DataError("Stored authorization association is invalid") from None

    def save(self, binding: AuthorizationBinding) -> None:
        with self._adapter.transaction() as connection:
            result = connection.execute("""INSERT INTO repo_account_authorizations
                (account_id, github_user_id, github_app_id, installation_id, client_id, credential_key, authorized_at, refresh_state)
                SELECT ?, ?, ?, ?, ?, ?, ?, 'ready' WHERE EXISTS (SELECT 1 FROM repo_accounts WHERE id = ?)
                ON CONFLICT(account_id) DO UPDATE SET github_user_id=excluded.github_user_id,
                    github_app_id=excluded.github_app_id, installation_id=excluded.installation_id,
                    client_id=excluded.client_id, credential_key=excluded.credential_key,
                    authorized_at=excluded.authorized_at, refresh_state='ready'""",
                (str(binding.account_id), binding.github_user_id, binding.github_app_id, binding.installation_id, binding.client_id, binding.credential_key, binding.authorized_at, str(binding.account_id)))
            if result.rowcount != 1:
                raise LookupError("Repo Account does not exist")

    def claim_refresh(self, account_id: UUID, credential_key: str) -> bool:
        with self._adapter.transaction() as connection:
            result = connection.execute("UPDATE repo_account_authorizations SET refresh_state='refreshing' WHERE account_id=? AND credential_key=? AND refresh_state='ready'", (str(account_id), credential_key))
            return result.rowcount == 1

    def finish_refresh(self, account_id: UUID, credential_key: str, *, succeeded: bool) -> bool:
        with self._adapter.transaction() as connection:
            result = connection.execute("UPDATE repo_account_authorizations SET refresh_state=? WHERE account_id=? AND credential_key=? AND refresh_state='refreshing'", ("ready" if succeeded else "attention", str(account_id), credential_key))
            return result.rowcount == 1

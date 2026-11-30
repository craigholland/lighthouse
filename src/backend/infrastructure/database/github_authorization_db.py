"""Implement non-secret binding persistence and compare-and-update refresh claims."""

import sqlite3
from uuid import UUID

from src.backend.domain.github.authorization import AuthorizationBinding
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter


class GithubAuthorizationDB:
    """SQLite implementation of AuthorizationBindingRepository.

    At most one binding is stored per account; save requires an existing account.
    Tokens reside in the protected store, not this schema. Individual SQL operations
    are transactional. Refresh transitions compare the credential reference/state
    to protect a newer reconnect,
    without supplying a joint vault transaction or automatic crash reconciliation.
    The caller owns adapter lifetime, same-thread use and explicit provisioning.
    """

    def __init__(self, adapter: SQLiteAdapter, *, initialize_schema: bool = True):
        """Retain the adapter and optionally provision the binding table immediately.

        Args:
            adapter: Caller-owned SQLite adapter.
            initialize_schema: Require the account table and create this table when
                true; request composition passes False.

        Provisioning seeds no bindings or credentials and does not repair schemas.
        Missing prerequisites and SQLite failures propagate.
        """
        self._adapter = adapter
        if initialize_schema:
            with adapter.transaction() as connection:
                connection.execute("SELECT uid FROM repo_accounts LIMIT 0")
                connection.execute("""CREATE TABLE IF NOT EXISTS repo_account_authorizations (
                    uid TEXT PRIMARY KEY NOT NULL,
                    repo_account_uid TEXT NOT NULL UNIQUE REFERENCES repo_accounts(uid),
                    github_user_id INTEGER NOT NULL,
                    github_app_id INTEGER NOT NULL,
                    installation_id INTEGER NOT NULL,
                    client_id TEXT NOT NULL,
                    credential_key TEXT NOT NULL UNIQUE,
                    authorized_at REAL NOT NULL,
                    refresh_state TEXT NOT NULL DEFAULT 'ready'
                        CHECK (refresh_state IN ('ready', 'refreshing', 'attention'))
                )""")

    def get(self, repo_account_uid: UUID) -> AuthorizationBinding | None:
        """Read and reconstruct one association, or return None for an unbound account.

        Raises:
            sqlite3.DataError: Stored identifiers, metadata or refresh state are invalid.

        This validates the stored binding shape, not current provider access or the
        existence/health of its separately protected credential entry.
        """
        with self._adapter.transaction() as connection:
            row = connection.execute("SELECT uid, repo_account_uid, github_user_id, github_app_id, installation_id, client_id, credential_key, authorized_at, refresh_state FROM repo_account_authorizations WHERE repo_account_uid = ?", (str(repo_account_uid),)).fetchone()
        if row is None:
            return None
        try:
            if any(type(row[index]) is not int or row[index] <= 0 for index in (2, 3, 4)) or not isinstance(row[5], str) or not row[5] or row[8] not in ("ready", "refreshing", "attention") or type(row[7]) not in (int, float) or row[7] <= 0:
                raise ValueError
            uid, repo_account_uid, key = UUID(row[0]), UUID(row[1]), str(UUID(row[6]))
            if str(uid) != row[0] or str(repo_account_uid) != row[1] or key != row[6]:
                raise ValueError
            return AuthorizationBinding(uid, repo_account_uid, *row[2:6], key, row[7], row[8])
        except (ValueError, TypeError, AttributeError):
            raise sqlite3.DataError("Stored authorization association is invalid") from None

    def save(self, binding: AuthorizationBinding) -> None:
        """Insert or replace an existing account's verified association in ready state.

        The supplied refresh_state is deliberately reset to ready for registration/
        reconnection; this is not a generic state-preserving save. Account metadata
        remains untouched. The supplied independent uid must match an existing
        binding; an upsert never replaces it. One transaction protects this write.

        Raises:
            LookupError: No owning account exists.
            ValueError: An existing account binding has a different immutable uid.
            sqlite3.Error: The transaction or uniqueness constraints fail.
        """
        with self._adapter.transaction() as connection:
            result = connection.execute("""INSERT INTO repo_account_authorizations
                (uid, repo_account_uid, github_user_id, github_app_id, installation_id, client_id, credential_key, authorized_at, refresh_state)
                SELECT ?, ?, ?, ?, ?, ?, ?, ?, 'ready' WHERE EXISTS (SELECT 1 FROM repo_accounts WHERE uid = ?)
                ON CONFLICT(repo_account_uid) DO UPDATE SET github_user_id=excluded.github_user_id,
                    github_app_id=excluded.github_app_id, installation_id=excluded.installation_id,
                    client_id=excluded.client_id, credential_key=excluded.credential_key,
                    authorized_at=excluded.authorized_at, refresh_state='ready'
                    WHERE repo_account_authorizations.uid=excluded.uid""",
                (str(binding.uid), str(binding.repo_account_uid), binding.github_user_id, binding.github_app_id, binding.installation_id, binding.client_id, binding.credential_key, binding.authorized_at, str(binding.repo_account_uid)))
            if result.rowcount != 1:
                if connection.execute("SELECT 1 FROM repo_accounts WHERE uid = ?", (str(binding.repo_account_uid),)).fetchone():
                    raise ValueError("Authorization binding identity cannot change")
                raise LookupError("Repo Account does not exist")

    def claim_refresh(self, repo_account_uid: UUID, credential_key: str) -> bool:
        """Change ready to refreshing only for the expected account/reference pair.

        Returns:
            Whether the compare-and-update changed one row. False includes absence,
            a newer binding or a non-ready state; operational errors still raise.

        The committed claim coordinates independent connections/processes. It can
        remain refreshing after a crash and is not automatically reclaimed.
        """
        with self._adapter.transaction() as connection:
            result = connection.execute("UPDATE repo_account_authorizations SET refresh_state='refreshing' WHERE repo_account_uid=? AND credential_key=? AND refresh_state='ready'", (str(repo_account_uid), credential_key))
            return result.rowcount == 1

    def finish_refresh(self, repo_account_uid: UUID, credential_key: str, *, succeeded: bool) -> bool:
        """Complete the exact refreshing association without replacing a newer reference.

        Args:
            repo_account_uid: Local account identity for the claimed operation.
            credential_key: Reference that must still own the claim.
            succeeded: True sets ready; False records attention-required state.

        Returns:
            Whether one matching refreshing row changed. False does not authorize a
            retry of a possibly consumed refresh credential.
        """
        with self._adapter.transaction() as connection:
            result = connection.execute("UPDATE repo_account_authorizations SET refresh_state=? WHERE repo_account_uid=? AND credential_key=? AND refresh_state='refreshing'", ("ready" if succeeded else "attention", str(repo_account_uid), credential_key))
            return result.rowcount == 1

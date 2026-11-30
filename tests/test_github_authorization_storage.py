"""Actual binding/schema/existing-only SQLite, and fail-closed vault boundaries."""

from tests.transaction_fakes import NoopTransactions

import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from src.backend.infrastructure.adapters.github.windows_credentials import WindowsCredentialStore
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.github_authorization_db import GithubAuthorizationDB
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB
from src.backend.domain.github.authorization import AuthorizationBinding
from src.backend.domain.errors.github import CredentialError
from src.backend.services.models.repo_account import RepoAccountCreate
from src.backend.services.repo_account_service import RepoAccountService
from tests.github_fakes import Clock, Provider


class AuthorizationStorageTests(unittest.TestCase):
    def test_writable_existing_only_never_creates_a_missing_file_and_preserves_defaults(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "absent.sqlite3"
            with self.assertRaises(sqlite3.OperationalError): SQLiteAdapter(path, existing_only=True)
            self.assertFalse(path.exists())
            with closing(SQLiteAdapter(path)) as adapter: RepoAccountDB(adapter)
            with closing(SQLiteAdapter(path, existing_only=True)) as adapter:
                account = RepoAccountService(RepoAccountDB(adapter, initialize_schema=False), transactions=NoopTransactions()).create(RepoAccountCreate(github_id=100, login="fixture", account_type="user"))
                self.assertEqual(RepoAccountDB(adapter, initialize_schema=False).get(account.uid).github_id, 100)
            with self.assertRaises(ValueError): SQLiteAdapter(":memory:", existing_only=True)

    def test_binding_provisioning_repeatability_file_reopen_and_no_plaintext_tokens(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "fixture.sqlite3"
            with closing(SQLiteAdapter(path)) as adapter:
                account = RepoAccountService(RepoAccountDB(adapter), transactions=NoopTransactions()).create(RepoAccountCreate(github_id=100, login="fixture", account_type="user"))
                repo = GithubAuthorizationDB(adapter)
                binding = AuthorizationBinding(uuid4(), account.uid, 10, 8, 11, "Iv-fixture", str(uuid4()), 100000)
                repo.save(binding)
                GithubAuthorizationDB(adapter)
                self.assertEqual(repo.get(account.uid), binding)
                self.assertEqual(RepoAccountService(RepoAccountDB(adapter), transactions=NoopTransactions()).get(account.uid), account)
            before = path.read_bytes()
            with closing(SQLiteAdapter(path, read_only=True)) as adapter:
                repo = GithubAuthorizationDB(adapter, initialize_schema=False)
                self.assertEqual(repo.get(account.uid), binding)
                with self.assertRaises(sqlite3.OperationalError): repo.save(binding)
            self.assertEqual(path.read_bytes(), before)
            self.assertNotIn(b"access_token", before); self.assertNotIn(b"refresh_token", before)

    def test_refresh_claim_serializes_connections_and_late_completion_cannot_replace_reconnection(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "fixture.sqlite3"
            with closing(SQLiteAdapter(path)) as adapter:
                account = RepoAccountService(RepoAccountDB(adapter), transactions=NoopTransactions()).create(RepoAccountCreate(github_id=100, login="fixture", account_type="user"))
                repo = GithubAuthorizationDB(adapter)
                binding = AuthorizationBinding(uuid4(), account.uid, 10, 8, 11, "Iv-fixture", str(uuid4()), 100000)
                repo.save(binding)
            with closing(SQLiteAdapter(path, existing_only=True)) as first, closing(SQLiteAdapter(path, existing_only=True)) as second:
                a, b = GithubAuthorizationDB(first, initialize_schema=False), GithubAuthorizationDB(second, initialize_schema=False)
                self.assertTrue(a.claim_refresh(account.uid, binding.credential_key))
                self.assertFalse(b.claim_refresh(account.uid, binding.credential_key))
                replacement = replace(binding, credential_key=str(uuid4()))
                b.save(replacement)
                self.assertFalse(a.finish_refresh(account.uid, binding.credential_key, succeeded=True))
                self.assertEqual(b.get(account.uid), replacement)

    def test_missing_schema_and_invalid_binding_propagate_without_initialization(self):
        with closing(SQLiteAdapter(":memory:")) as adapter:
            repo = GithubAuthorizationDB(adapter, initialize_schema=False)
            with self.assertRaises(sqlite3.OperationalError): repo.get(uuid4())
            with self.assertRaises(sqlite3.OperationalError): GithubAuthorizationDB(adapter)
            account = RepoAccountService(RepoAccountDB(adapter), transactions=NoopTransactions()).create(RepoAccountCreate(github_id=100, login="fixture", account_type="user"))
            repo = GithubAuthorizationDB(adapter)
            with self.assertRaises(LookupError): repo.save(AuthorizationBinding(uuid4(), uuid4(), 10, 8, 11, "Iv-fixture", str(uuid4()), 100000))
            repo.save(AuthorizationBinding(uuid4(), account.uid, 10, 8, 11, "Iv-fixture", str(uuid4()), 100000))
            with adapter.transaction() as connection: connection.execute("UPDATE repo_account_authorizations SET credential_key='not-a-key'")
            with self.assertRaises(sqlite3.DataError): repo.get(account.uid)

    def test_unavailable_platform_vault_never_falls_back_to_files_and_invalid_targets_are_rejected(self):
        with patch("src.backend.infrastructure.adapters.github.windows_credentials.sys.platform", "other"):
            store = WindowsCredentialStore("test-owned-namespace")
        self.assertFalse(store.available)
        tokens = Provider(Clock()).tokens
        for action in (lambda: store.put(str(uuid4()), tokens), lambda: store.get(str(uuid4())), lambda: store.delete(str(uuid4())), lambda: store.get("../../other-credential")):
            with self.assertRaises(CredentialError): action()


if __name__ == "__main__": unittest.main()

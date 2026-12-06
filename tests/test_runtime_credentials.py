"""Check enrollment sequencing with synthetic keys and worker-local fake ports."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import UUID

from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import CredentialDownloadUnavailableError
from src.backend.domain.registry import AgentRuntime
from src.backend.domain.runtime_credential import GeneratedRuntimeKey, PossessionState, RuntimePossession
from src.backend.services.models.runtime_credentials import CredentialRedemption
from src.backend.services.runtime_credential_service import RuntimeCredentialDownloads, RuntimeCredentialService


class RuntimeCredentialTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 5, tzinfo=UTC)
        self.in_scope = False
        self.fail_commit = False
        self.runtime = AgentRuntime(UUID(int=1), UUID(int=2), UUID(int=3), "Codex A", "codex")
        self.credentials = {}
        self.audits = []

        @contextmanager
        def transaction(*, read_only=False):
            self.assertFalse(self.in_scope)
            self.in_scope = True
            try:
                yield
                if self.fail_commit and not read_only:
                    raise PersistenceError(outcome_unknown=True)
            finally:
                self.in_scope = False

        def get_runtime(uid, *, for_update=False):
            self.assertTrue(self.in_scope)
            return self.runtime if uid == self.runtime.uid else None

        def save_runtime(runtime):
            self.assertTrue(self.in_scope)
            self.runtime = runtime

        def save_credential(credential):
            self.assertTrue(self.in_scope)
            self.credentials[credential.uid] = credential

        def audit(record):
            self.assertTrue(self.in_scope)
            self.audits.append(record)

        def generate():
            self.assertFalse(self.in_scope)
            return GeneratedRuntimeKey(b"synthetic-public-key", b"synthetic-private-key")

        self.repository = SimpleNamespace(
            get_runtime=get_runtime, save_runtime=save_runtime,
            get_credential=self.credentials.get, add_credential=save_credential,
            save_credential=save_credential,
        )
        self.transactions = SimpleNamespace(transaction=transaction)
        self.audit = SimpleNamespace(append=audit)
        self.keys = Mock()
        self.keys.generate.side_effect = generate
        self.downloads = RuntimeCredentialDownloads()
        self.service = RuntimeCredentialService(
            self.repository, self.transactions, self.audit, self.keys,
            self.downloads, clock=lambda: self.now,
        )
        self.owner = OwnerAuthority()

    def redemption(self, issue):
        return CredentialRedemption(
            runtime_uid=self.runtime.uid, credential_uid=issue.summary.credential_uid,
            download_handle=issue.download_handle,
        )

    def test_native_download_is_one_use_and_saved_does_not_mean_proven(self):
        issue = self.service.issue(self.runtime.uid, owner=self.owner)
        result = self.service.redeem(self.redemption(issue), owner=self.owner)
        self.assertEqual(result.filename, f"{self.runtime.uid}.pem")
        self.assertNotIn("synthetic-private-key", repr(result))
        self.assertNotIn("synthetic-private-key", result.model_dump_json())
        with self.assertRaises(CredentialDownloadUnavailableError):
            self.service.redeem(self.redemption(issue), owner=self.owner)
        summary = self.service.confirm_saved(self.runtime.uid, issue.summary.credential_uid, owner=self.owner)
        self.assertEqual(summary.saved_datetime, self.now)
        self.assertIsNot(summary.possession, PossessionState.PROVEN)
        self.assertTrue(all("synthetic-private-key" not in repr(record) for record in self.audits))

    def test_replacement_preserves_runtime_and_revokes_previous_authority(self):
        old = self.service.issue(self.runtime.uid, owner=self.owner)
        original_uid = self.runtime.uid
        new = self.service.issue(original_uid, owner=self.owner)
        self.assertEqual(self.runtime.uid, original_uid)
        self.assertNotEqual(old.summary.credential_uid, new.summary.credential_uid)
        self.assertEqual(self.credentials[old.summary.credential_uid].revoked_datetime, self.now)
        with self.assertRaises(CredentialDownloadUnavailableError):
            self.service.redeem(self.redemption(old), owner=self.owner)
        self.service.revoke(original_uid, owner=self.owner)
        self.assertIsNone(self.runtime.credential_ref)
        self.assertEqual(self.credentials[new.summary.credential_uid].revoked_datetime, self.now)

    def test_expired_or_restarted_buffer_cannot_recover_private_key(self):
        issue = self.service.issue(self.runtime.uid, owner=self.owner)
        self.now += timedelta(minutes=6)
        with self.assertRaises(CredentialDownloadUnavailableError):
            self.service.redeem(self.redemption(issue), owner=self.owner)
        with self.assertRaises(CredentialDownloadUnavailableError):
            RuntimeCredentialDownloads().take(self.redemption(issue), self.now)

    def test_unknown_commit_never_publishes_a_download(self):
        self.fail_commit = True
        self.downloads.stash = Mock(wraps=self.downloads.stash)
        with self.assertRaises(PersistenceError) as error:
            self.service.issue(self.runtime.uid, owner=self.owner)
        self.assertTrue(error.exception.outcome_unknown)
        self.keys.generate.assert_called_once()
        self.downloads.stash.assert_not_called()

    def test_node_proof_is_queried_without_a_database_scope(self):
        issue = self.service.issue(self.runtime.uid, owner=self.owner)

        def get_possession(runtime_uid, credential_uid):
            self.assertFalse(self.in_scope)
            return RuntimePossession(runtime_uid, credential_uid, self.now)

        service = RuntimeCredentialService(
            self.repository, self.transactions, self.audit, self.keys, self.downloads,
            proof=SimpleNamespace(get_possession=get_possession), clock=lambda: self.now,
        )
        self.assertEqual(service.summary(self.runtime.uid).credential_uid, issue.summary.credential_uid)
        self.assertIs(service.summary(self.runtime.uid).possession, PossessionState.PROVEN)

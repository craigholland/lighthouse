"""Exercise the single selected protected store using disposable synthetic values."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from src.backend.domain.errors.github import CredentialError
from src.backend.domain.github.authorization import GithubTokens
from src.backend.infrastructure.adapters.github.encrypted_file_credentials import EncryptedFileCredentialStore
from src.backend.infrastructure.configuration import CredentialStoreSettings, RuntimeSettings
from tools.provision_credential_key import provision


class EncryptedCredentialTests(unittest.TestCase):
    """Verify retained protection and discriminate absence from unavailable storage."""

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.directory, self.key = root / "records", root / "install.key"
        self.directory.mkdir(mode=0o700)
        provision(self.key)
        self.settings = CredentialStoreSettings(str(self.directory), str(self.key))
        self.store = EncryptedFileCredentialStore(self.settings)
        self.reference = str(uuid4())
        self.record = self.directory / self.reference
        self.first = GithubTokens("test-only-access-1", "test-only-refresh-1", 50.5, 90)
        self.second = GithubTokens("test-only-access-2", "test-only-refresh-2", 70, 99.5)

    def test_lifecycle_retains_only_ciphertext_in_a_private_file(self):
        self.assertFalse(self.store.available)
        self.assertIsNone(self.store.get(self.reference))
        self.store.put(self.reference, self.first)
        initial = self.record.read_bytes()
        self.assertNotIn(self.first.access_token.encode(), initial)
        self.assertNotIn(self.first.refresh_token.encode(), initial)
        if os.name == "posix":
            self.assertEqual(self.record.stat().st_mode & 0o777, 0o600)
        reopened = EncryptedFileCredentialStore(self.settings)
        self.assertEqual(reopened.get(self.reference), self.first)
        reopened.put(self.reference, self.second)
        self.assertEqual(self.store.get(self.reference), self.second)
        self.assertEqual(list(self.directory.iterdir()), [self.record])
        reopened.delete(self.reference)
        reopened.delete(self.reference)
        self.assertIsNone(self.store.get(self.reference))

    def test_wrong_and_corrupt_record_are_not_treated_as_absent(self):
        self.store.put(self.reference, self.first)
        wrong = self.key.parent / "wrong.key"
        provision(wrong)
        other = EncryptedFileCredentialStore(CredentialStoreSettings(str(self.directory), str(wrong)))
        other.refresh_availability()
        self.assertTrue(other.available)  # It proves only readable, well-formed configuration.
        with self.assertRaisesRegex(CredentialError, "^Protected credential read failed$"):
            other.get(self.reference)
        self.record.write_bytes(b"synthetic-corruption")
        with self.assertRaisesRegex(CredentialError, "^Protected credential read failed$"):
            self.store.get(self.reference)

    def test_broken_setup_and_invalid_reference_fail_closed(self):
        with self.assertRaises(CredentialError):
            self.store.get("../unsafe")
        for settings in (CredentialStoreSettings(), self.settings):
            if settings == self.settings:
                self.key.write_bytes(b"bad")
            store = EncryptedFileCredentialStore(settings)
            store.refresh_availability()
            self.assertFalse(store.available)
            for operation in (lambda: store.get(self.reference), lambda: store.put(self.reference, self.first),
                              lambda: store.delete(self.reference)):
                with self.assertRaisesRegex(CredentialError, "^Protected credential configuration is unavailable$"):
                    operation()
        self.key.unlink()
        provision(self.key)
        self.directory.rmdir()
        with self.assertRaises(CredentialError):
            self.store.get(self.reference)
        self.assertFalse(self.directory.exists())

    def test_failed_replace_preserves_previous_value_and_cleans_temporary_ciphertext(self):
        self.store.put(self.reference, self.first)
        with patch("src.backend.infrastructure.adapters.github.encrypted_file_credentials.os.replace",
                   side_effect=OSError("private location")):
            with self.assertRaisesRegex(CredentialError, "^Protected credential write could not be confirmed$"):
                self.store.put(self.reference, self.second)
        self.assertEqual(self.store.get(self.reference), self.first)
        self.assertEqual(list(self.directory.iterdir()), [self.record])

    def test_settings_are_lazy_and_provisioning_will_not_overwrite(self):
        with patch("pathlib.Path.open", side_effect=AssertionError("unexpected read")):
            runtime = RuntimeSettings.from_environment(database_url="postgresql+psycopg://fixture/test",
                environment={"LIGHTHOUSE_CREDENTIAL_DIRECTORY": str(self.directory),
                             "LIGHTHOUSE_CREDENTIAL_KEY_FILE": str(self.key)})
            store = EncryptedFileCredentialStore(runtime.credential_store)
            self.assertFalse(store.available)
            self.assertNotIn(str(self.key), repr(runtime))
        self.assertEqual(runtime.credential_store, self.settings)
        before = self.key.read_bytes()
        with self.assertRaises(FileExistsError):
            provision(self.key)
        self.assertEqual(self.key.read_bytes(), before)


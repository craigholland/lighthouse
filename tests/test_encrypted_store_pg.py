"""Verify real encrypted retention across the existing PostgreSQL workflow boundaries."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import text

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.infrastructure.adapters.github.encrypted_file_credentials import EncryptedFileCredentialStore
from src.backend.infrastructure.configuration import CredentialStoreSettings
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.models.repository import ProjectRegistration
from src.backend.services.project_registration import ProjectRegistrationService
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.repository_discovery import RepositoryDiscoveryService
from tests.github_fakes import Clock, Provider, Timer
from tests.postgres_fixtures import PostgresTestCase
from tools.provision_credential_key import provision


class EncryptedStorePostgresWorkflowTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        root = Path(private.name)
        directory, key = root / "encrypted", root / "install.key"
        directory.mkdir(mode=0o700)
        provision(key)
        self.store = EncryptedFileCredentialStore(CredentialStoreSettings(str(directory), str(key)))
        self.references = []
        original = self.store._configured

        def guarded():
            self.assertEqual(self.database.engine.pool.checkedout(), 0)
            return original()
        self.store._configured = guarded
        self.store.refresh_availability()
        self.assertTrue(self.store.available)
        put = self.store.put

        def retain(reference, value):
            self.references.append(reference)
            return put(reference, value)
        self.store.put = retain
        self.clock = Clock()
        self.provider = Provider(self.clock)
        self.auth = GithubAuthorizationService(self.provider, self.store, now=self.clock, timer_factory=Timer)
        self.registration = RepoAccountRegistrationService(self.auth, self.store, now=self.clock)
        self.access = AccountAuthorizationService(self.provider, self.store, now=self.clock)
        self.discovery = RepositoryDiscoveryService(self.access, self.provider, monotonic=self.clock)

    def register(self):
        attempt=self.auth.start()['attempt_id'];self.clock.advance(5)
        self.assertEqual(self.auth.poll(attempt)['status'],'authorized')
        candidate=self.auth.candidates(attempt)[0][0]
        return self.registration.register(attempt,candidate,'Synthetic',self.accounts,self.resources.bindings,
            transactions=self.resources.transactions)

    def binding(self,uid):
        with self.resources.transactions.transaction():return self.resources.bindings.get(uid)

    def test_registration_refresh_reconnection_and_project_use_real_encrypted_store_without_pg_connections_during_io(self):
        saved=self.register();original=self.binding(saved.account.uid)
        self.assertTrue(self.store.get(original.credential_key)==self.provider.tokens)
        self.clock.advance(28801)
        self.assertEqual(self.access.check(saved.account.uid,self.accounts,self.resources.bindings,
            transactions=self.resources.transactions)['state'],'completed')
        refreshed=self.binding(saved.account.uid)
        self.assertEqual(refreshed.credential_key,original.credential_key)
        self.assertFalse(self.store.get(refreshed.credential_key).access_token==self.provider.tokens.access_token)
        self.provider.tokens=replace(self.provider.tokens,expires_at=self.clock()+28800)
        reconnected=self.register();current=self.binding(saved.account.uid)
        self.assertEqual(reconnected.account.uid,saved.account.uid)
        self.assertEqual(current.uid,original.uid)
        self.assertIsNone(self.store.get(refreshed.credential_key))
        registration=ProjectRegistrationService(self.discovery,self.access)
        project=registration.register(ProjectRegistration(repo_account_uid=saved.account.uid,
            github_repository_id=101,name='Synthetic Project',description=''),self.accounts,self.resources.bindings,
            self.projects,transactions=self.resources.transactions)
        self.assertEqual(self.projects.get(project.uid),project)

    def test_failed_atomic_binding_commit_compensates_real_encrypted_store_write(self):
        with self.connection() as connection:
            connection.exec_driver_sql("CREATE FUNCTION reject_binding() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic binding failure'; END $$")
            connection.exec_driver_sql('CREATE TRIGGER reject_binding BEFORE INSERT ON repo_account_authorizations FOR EACH ROW EXECUTE FUNCTION reject_binding()')
        with self.assertRaises(PersistenceError):self.register()
        self.assertEqual(self.accounts.list(),())
        self.assertEqual(len(self.references),1)
        self.assertIsNone(self.store.get(self.references[0]))
        with self.connection() as connection:
            self.assertEqual(connection.scalar(text('SELECT count(*) FROM repo_account_authorizations')),0)

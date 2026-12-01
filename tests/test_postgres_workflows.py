"""Prove real PostgreSQL workflow atomicity and external-I/O transaction separation."""

from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from src.backend.domain.errors.github import FlowError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.infrastructure.database.repositories.authorization_binding_repository import AuthorizationBindingRepository
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.models.repository import ProjectRegistration
from src.backend.services.project_registration import ProjectRegistrationService
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.repository_discovery import RepositoryDiscoveryService
from tests.github_fakes import Clock, Provider, Store, Timer
from tests.postgres_fixtures import PostgresTestCase


class PostgresWorkflowTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        self.clock, self.store = Clock(), Store()
        self.provider = Provider(self.clock)
        self.external_calls = []
        for dependency, names in ((self.provider, ("application","begin","exchange","user","owners","repositories","refresh")),
                                  (self.store, ("put","get","delete"))):
            for name in names:
                original = getattr(dependency, name)
                def guarded(*args, _original=original, _name=name, **kwargs):
                    self.assertEqual(self.database.engine.pool.checkedout(), 0, "External call held a database connection")
                    self.external_calls.append(_name)
                    result = _original(*args, **kwargs)
                    self.assertEqual(self.database.engine.pool.checkedout(), 0, "External callback left a transaction open")
                    return result
                setattr(dependency, name, guarded)
        self.auth = GithubAuthorizationService(self.provider, self.store, now=self.clock, timer_factory=Timer)
        self.registration = RepoAccountRegistrationService(self.auth, self.store, now=self.clock)
        self.access = AccountAuthorizationService(self.provider, self.store, now=self.clock)
        self.discovery = RepositoryDiscoveryService(self.access, self.provider, monotonic=self.clock)
        self.project_registration = ProjectRegistrationService(self.discovery, self.access)

    def authorized(self):
        attempt = self.auth.start()["attempt_id"]
        self.clock.advance(5)
        self.assertEqual(self.auth.poll(attempt)["status"], "authorized")
        return attempt, self.auth.candidates(attempt)[0][0]

    def register(self):
        return self.save(*self.authorized())

    def save(self, attempt, candidate):
        return self.registration.register(attempt, candidate, "Original", self.accounts, self.resources.bindings,
            transactions=self.resources.transactions)

    def binding(self, uid):
        with self.resources.transactions.transaction(): return self.resources.bindings.get(uid)

    def test_complete_registration_discovery_creation_and_check_have_no_transaction_during_external_io(self):
        saved = self.register()
        selections = self.discovery.discover(saved.account.uid, self.accounts, self.resources.bindings,
            self.projects, transactions=self.resources.transactions)
        self.assertEqual(len(selections), 1)
        project = self.project_registration.register(ProjectRegistration(repo_account_uid=saved.account.uid,
            github_repository_id=101, name="Project", description=""), self.accounts, self.resources.bindings,
            self.projects, transactions=self.resources.transactions)
        self.assertEqual(self.projects.get(project.uid), project)
        self.assertEqual(self.access.check(saved.account.uid, self.accounts, self.resources.bindings,
            transactions=self.resources.transactions)["state"], "completed")
        self.assertTrue({"application","begin","exchange","user","owners","repositories","put","get"}.issubset(self.external_calls))

    def test_real_binding_failure_rolls_back_both_new_records_and_cleans_credential(self):
        attempt, candidate = self.authorized()
        with self.connection() as connection:
            connection.exec_driver_sql("CREATE FUNCTION reject_binding() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'controlled binding failure'; END $$")
            connection.exec_driver_sql("CREATE TRIGGER reject_binding BEFORE INSERT ON repo_account_authorizations FOR EACH ROW EXECUTE FUNCTION reject_binding()")
        with self.assertRaises(PersistenceError): self.save(attempt, candidate)
        self.assertEqual(self.accounts.list(), ())
        self.assertEqual(self.store.records, {})
        with self.connection() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM repo_account_authorizations")), 0)
            connection.exec_driver_sql("DROP TRIGGER reject_binding ON repo_account_authorizations")
        saved = self.save(attempt, candidate)
        self.assertFalse(saved.already_registered)
        self.assertEqual(len(self.accounts.list()), 1)

    def test_reconnect_preserves_metadata_and_binding_identity_and_reports_cleanup_failure(self):
        first = self.register()
        binding = self.binding(first.account.uid)
        self.store.fail_delete = True
        second = self.register()
        current = self.binding(first.account.uid)
        self.assertEqual(second.account, first.account)
        self.assertTrue(second.already_registered)
        self.assertTrue(second.warning)
        self.assertEqual(current.uid, binding.uid)
        self.assertNotEqual(current.credential_key, binding.credential_key)
        self.assertEqual(len(self.store.records), 2)

    def test_committed_account_and_binding_ack_failure_reconciles_exact_reference(self):
        dialect = self.database.engine.dialect
        commit, save = dialect.do_commit, AuthorizationBindingRepository.save
        armed = []
        def flush(repository, binding):
            save(repository, binding)
            armed.append(True)
        def lose_ack(connection):
            commit(connection)
            if armed:
                armed.clear()
                raise OperationalError("", {}, RuntimeError("controlled lost commit acknowledgement"))
        with patch.object(AuthorizationBindingRepository, "save", flush), patch.object(dialect, "do_commit", lose_ack):
            saved = self.register()
        binding = self.binding(saved.account.uid)
        self.assertIn(binding.credential_key, self.store.records)
        self.assertEqual(self.external_calls.count("put"), 1)
        self.assertEqual(self.external_calls.count("exchange"), 1)
        self.assertEqual(len(self.accounts.list()), 1)

    def test_unreadable_commit_outcome_retains_secret_and_freezes_attempt(self):
        attempt, candidate = self.authorized()
        dialect = self.database.engine.dialect
        commit, save, get = dialect.do_commit, AuthorizationBindingRepository.save, AuthorizationBindingRepository.get
        armed, unreadable = [], []
        def flush(repository, binding):
            save(repository, binding)
            armed.append(True)
        def lose_ack(connection):
            commit(connection)
            if armed:
                armed.clear()
                unreadable.append(True)
                raise OperationalError("", {}, RuntimeError("controlled lost commit acknowledgement"))
        def unavailable(repository, uid):
            if unreadable: raise PersistenceError()
            return get(repository, uid)
        with patch.object(AuthorizationBindingRepository,"save",flush), patch.object(dialect,"do_commit",lose_ack), patch.object(AuthorizationBindingRepository,"get",unavailable):
            with self.assertRaises(FlowError) as raised: self.save(attempt, candidate)
        self.assertEqual(raised.exception.code, "registration_uncertain")
        self.assertEqual(self.auth.status(attempt)["status"], "failed")
        self.assertEqual(len(self.accounts.list()), 1)
        self.assertEqual(len(self.store.records), 1)
        with self.assertRaises(FlowError): self.save(attempt, candidate)
        self.assertEqual(self.external_calls.count("put"), 1)

    def test_refresh_claim_is_committed_before_provider_and_store_rotation(self):
        saved = self.register()
        binding = self.binding(saved.account.uid)
        self.store.records[binding.credential_key] = replace(self.provider.tokens, expires_at=self.clock()-1)
        observed = []
        self.provider.on_refresh = lambda: observed.append(self.binding(saved.account.uid).refresh_state)
        result = self.access.authorize(saved.account.uid, self.accounts, self.resources.bindings,
            transactions=self.resources.transactions)
        self.assertEqual(observed, ["refreshing"])
        self.assertEqual(self.binding(saved.account.uid).refresh_state, "ready")
        self.assertEqual(result.tokens.refresh_token, "fixture-rotated-refresh")

    def test_late_rotation_cannot_finish_or_replace_new_reconnection(self):
        saved = self.register()
        binding = self.binding(saved.account.uid)
        self.store.records[binding.credential_key] = replace(self.provider.tokens, expires_at=self.clock()-1)
        replacement = replace(binding, credential_key=str(uuid4()))
        def reconnect():
            self.store.put(replacement.credential_key, self.provider.tokens)
            with self.resources.transactions.transaction(): self.resources.bindings.save(replacement)
        self.provider.on_refresh = reconnect
        with self.assertRaises(FlowError):
            self.access.authorize(saved.account.uid, self.accounts, self.resources.bindings,
                transactions=self.resources.transactions)
        self.assertEqual(self.binding(saved.account.uid), replacement)
        self.assertNotIn(binding.credential_key, self.store.records)
        self.assertIn(replacement.credential_key, self.store.records)

    def test_final_project_transaction_revalidates_generation_after_external_check(self):
        saved = self.register()
        binding = self.binding(saved.account.uid)
        original = self.access.ensure_current
        checks = []
        def drift(*args, **kwargs):
            original(*args, **kwargs)
            checks.append(True)
            if len(checks) == 2:
                with self.connection() as connection:
                    connection.execute(text("UPDATE repo_account_authorizations SET refresh_state='attention' WHERE uid=:uid"), {"uid":binding.uid})
        with patch.object(self.access, "ensure_current", drift), self.assertRaises(FlowError):
            self.project_registration.register(ProjectRegistration(repo_account_uid=saved.account.uid,
                github_repository_id=101, name="Rejected", description=""), self.accounts, self.resources.bindings,
                self.projects, transactions=self.resources.transactions)
        self.assertEqual(self.projects.list(), ())

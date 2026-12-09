"""Verify fresh repository registration policy through the application Service."""

from tests.transaction_fakes import NoopTransactions

import unittest
from dataclasses import replace
from unittest.mock import patch
from uuid import UUID, uuid4

from pydantic import ValidationError

from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.domain.errors.project import DuplicateRepositoryError
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.models.project import ProjectUpdate
from src.backend.services.models.repository import ProjectRegistration
from src.backend.services.project_registration import ProjectRegistrationService
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.repo_account_service import RepoAccountService
from src.backend.services.repository_discovery import RepositoryDiscoveryService
from tests.github_fakes import Accounts, Bindings, Clock, Provider, Store, Timer
from tests.test_project_service import MemoryProjectRepository


def register_account(clock, provider, store, accounts, bindings, *, transactions=None):
    attempts = GithubAuthorizationService(provider, store, now=clock, timer_factory=Timer)
    save = RepoAccountRegistrationService(attempts, store, now=clock)
    attempt = attempts.start()["attempt_id"]
    clock.advance(5)
    attempts.poll(attempt)
    return save.register(attempt, attempts.candidates(attempt)[0][0], "Fixture", accounts, bindings, transactions=transactions or NoopTransactions()).account


class ProjectRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.clock, self.store = Clock(), Store()
        self.provider = Provider(self.clock)
        self.accounts = RepoAccountService(Accounts(), transactions=NoopTransactions())
        self.bindings = Bindings(self.accounts)
        self.account = register_account(self.clock, self.provider, self.store, self.accounts, self.bindings)
        self.access = AccountAuthorizationService(self.provider, self.store, now=self.clock)
        self.discovery = RepositoryDiscoveryService(self.access, self.provider, monotonic=self.clock)
        self.registration = ProjectRegistrationService(self.discovery, self.access)
        self.repository = MemoryProjectRepository()
        self.repository.accounts = {self.account.uid}
        self.projects = ProjectService(self.repository, transactions=NoopTransactions())
        self.input = ProjectRegistration(repo_account_uid=self.account.uid, github_repository_id=101, name=" My Project ", description=" User text \n")

    def save(self):
        return self.registration.register(self.input, self.accounts, self.bindings, self.projects, transactions=NoopTransactions())

    def test_canonical_creation_preserves_input_and_uses_fresh_renamed_repository(self):
        self.discovery.discover(self.account.uid, self.accounts, self.bindings, self.projects, transactions=NoopTransactions())
        self.provider.repository_rows = (replace(self.provider.repository_rows[0], name="renamed", full_name="new-login/renamed"),)
        with patch.object(self.projects, "create", wraps=self.projects.create) as canonical:
            saved = self.save()
        self.assertEqual(canonical.call_count, 1)
        self.assertEqual(len(self.provider.repository_calls), 2)
        self.assertEqual((saved.repo_account_uid, saved.github_repository_id, saved.github_repository), (self.account.uid, 101, "new-login/renamed"))
        self.assertEqual((saved.name, saved.description), ("My Project", " User text \n"))
        self.assertEqual(saved.uid.version, 7)
        self.assertNotEqual(saved.uid, self.account.uid)
        self.assertEqual(self.projects.get(saved.uid), saved)
        self.assertEqual(len(self.repository.added), 1)
        updated = self.projects.update(saved.uid, ProjectUpdate(name="Edited", description="Changed"))
        self.assertEqual((updated.uid, updated.repo_account_uid, updated.github_repository_id, updated.github_repository), (saved.uid, saved.repo_account_uid, 101, saved.github_repository))

    def test_selection_is_not_authority_after_archive_removal_or_transfer(self):
        original = self.provider.repository_rows
        self.discovery.discover(self.account.uid, self.accounts, self.bindings, self.projects, transactions=NoopTransactions())
        for rows, failure, code in (((replace(original[0], archived=True),), FlowError, "repository_archived"), ((), FlowError, "repository_inaccessible"), ((replace(original[0], github_owner_id=200),), ProviderError, "invalid_response")):
            self.provider.repository_rows = rows
            with self.subTest(rows=rows), self.assertRaises(failure) as raised:
                self.save()
            self.assertEqual(getattr(raised.exception, "code", getattr(raised.exception, "kind", None)), code)
        self.assertEqual(self.repository.projects, {})

    def test_no_client_fullname_or_invalid_native_external_identity(self):
        for extra in ({"github_repository": "forged/name"}, {"github_owner_id": 100}, {"access_token": "secret"}):
            with self.assertRaises(ValidationError): ProjectRegistration(**(self.input.model_dump() | extra))
        for uid in (True, "101", 1.5, 0, -1, 2**63):
            with self.subTest(uid=uid), self.assertRaises(ValidationError):
                ProjectRegistration(**(self.input.model_dump() | {"github_repository_id": uid}))

    def test_stale_binding_or_same_reference_rotated_generation_prevents_creation(self):
        binding = self.bindings.get(self.account.uid)
        def reconnect(): self.bindings.rows[self.account.uid] = replace(binding, credential_key=str(uuid4()))
        self.provider.on_repositories = reconnect
        with self.assertRaises(FlowError): self.save()
        self.bindings.rows[self.account.uid] = binding
        def rotate(): self.store.records[binding.credential_key] = replace(self.provider.tokens, access_token="new-generation")
        self.provider.on_repositories = rotate
        with self.assertRaises(FlowError): self.save()
        self.assertEqual(self.repository.projects, {})

    def test_final_generation_check_after_observation(self):
        observe = self.discovery.observe
        def stale(*args, **kwargs):
            result = observe(*args, **kwargs)
            self.bindings.rows[self.account.uid] = replace(result[0].binding, refresh_state="attention")
            return result
        with patch.object(self.discovery, "observe", side_effect=stale), self.assertRaises(FlowError): self.save()
        self.assertEqual(self.repository.projects, {})

    def test_duplicate_provider_storage_and_ambiguous_acknowledgement_are_not_false_success(self):
        first = self.save()
        with self.assertRaises(DuplicateRepositoryError): self.save()
        self.assertEqual(self.projects.list(), (first,))
        self.repository.projects.clear()
        add = self.repository.add
        def lost_ack(project):
            add(project)
            raise OSError("synthetic acknowledgement lost after write")
        self.repository.add = lost_ack
        with self.assertRaises(OSError): self.save()
        self.assertEqual(len(self.repository.projects), 1)
        self.provider.repository_error = ProviderError("unavailable")
        with self.assertRaises(ProviderError): self.save()
        self.provider.repository_error = None
        self.store.fail_get = True
        with self.assertRaises(CredentialError): self.save()

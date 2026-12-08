"""Repository discovery through real services and deterministic provider/HTTP fixtures."""

from tests.transaction_fakes import NoopTransactions

import io
import unittest
from dataclasses import FrozenInstanceError, replace
from urllib.error import HTTPError
from uuid import uuid4
from types import SimpleNamespace

from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.domain.github.identity import GithubOwner
from src.backend.domain.github.repository import GithubRepository
from src.backend.domain.administration import OwnerAuthority
from src.backend.infrastructure.adapters.github.github_authorization import GithubAuthorization
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.models.project import ProjectCreate
from src.backend.services.models.repo_account import RepoAccountCreate
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.repo_account_service import RepoAccountService
from src.backend.services.project_service import ProjectService
from src.backend.services.repository_discovery import RepositoryDiscoveryService
from tests.github_fakes import Accounts, Bindings, Clock, Provider, Store, Timer
from tests.test_github_provider import Opener, Response
from tests.test_project_service import MemoryProjectRepository


class RepositoryDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.clock, self.store = Clock(), Store()
        self.provider = Provider(self.clock)
        self.accounts_repository = Accounts()
        self.accounts = RepoAccountService(self.accounts_repository, transactions=NoopTransactions())
        self.bindings = Bindings(self.accounts)
        attempts = GithubAuthorizationService(self.provider, self.store, now=self.clock, timer_factory=Timer)
        registration = RepoAccountRegistrationService(attempts, self.store, now=self.clock)
        attempt = attempts.start()["attempt_id"]
        self.clock.advance(5)
        attempts.poll(attempt)
        self.account = registration.register(attempt, attempts.candidates(attempt)[0][0], "", self.accounts, self.bindings, transactions=NoopTransactions()).account
        self.access = AccountAuthorizationService(self.provider, self.store, now=self.clock)
        self.discovery = RepositoryDiscoveryService(self.access, self.provider, monotonic=self.clock)
        self.project_repository = MemoryProjectRepository()
        self.project_repository.accounts = {self.account.uid}
        self.projects = ProjectService(self.project_repository, transactions=NoopTransactions())
        self.provider.repository_rows = (
            GithubRepository(31, 100, "zeta", "synthetic-user/zeta", "Private", True, False),
            GithubRepository(32, 100, "alpha", "synthetic-user/alpha", "Public", False, False),
            GithubRepository(33, 100, "Archived", "synthetic-user/Archived", "", False, True),
            GithubRepository(34, 100, "Alpha", "synthetic-user/Alpha", "", False, False),
        )

    def discover(self):
        return self.discovery.discover(self.account.uid, self.accounts, self.bindings, self.projects, transactions=NoopTransactions())

    def test_public_private_archive_filter_and_deterministic_alphabetical_order(self):
        rows = self.discover()
        self.assertEqual([row.name for row in rows], ["Alpha", "alpha", "zeta"])
        self.assertEqual([row.private for row in rows], [False, False, True])
        self.assertTrue(all(not row.already_registered and row.project_uid is None for row in rows))
        self.assertEqual(self.provider.repository_calls[0][1].installation_id, 11)
        self.assertTrue(all("token" not in str(row.model_dump()) for row in rows))

    def test_inactive_project_remains_registered_under_its_original_identity(self):
        saved = self.projects.create(ProjectCreate(repo_account_uid=self.account.uid, github_repository_id=31,
            github_repository="synthetic-user/zeta", name="Retained", description=""))
        self.projects._audit = SimpleNamespace(append=lambda audit: None)
        self.projects.delete(saved.uid, owner=OwnerAuthority())
        selection = next(row for row in self.discover() if row.github_repository_id == 31)
        self.assertTrue(selection.already_registered)
        self.assertEqual(selection.project_uid, saved.uid)
        self.assertEqual(selection.project_state.value, "INACTIVE")
        self.assertNotIn("project_state", selection.model_dump(mode="json"))

    def test_registration_status_uses_numeric_identity_despite_rename_and_other_owner(self):
        other = self.accounts.create(RepoAccountCreate(github_id=200, login="other", account_type="organization"))
        self.project_repository.accounts.add(other.uid)
        existing = self.projects.create(ProjectCreate(repo_account_uid=other.uid, github_repository_id=32, github_repository="old-owner/old-name", name="Stored", description="Keep"))
        rows = self.discover()
        selected = next(row for row in rows if row.github_repository_id == 32)
        self.assertTrue(selected.already_registered)
        self.assertEqual(selected.project_uid, existing.uid)
        self.assertEqual(selected.full_name, "synthetic-user/alpha")

    def test_empty_success_differs_from_provider_and_storage_failures(self):
        self.provider.repository_rows = ()
        self.assertEqual(self.discover(), ())
        for kind in ("rate_limited", "unavailable", "revoked", "denied", "invalid_response"):
            self.provider.repository_error = ProviderError(kind)
            with self.subTest(kind=kind), self.assertRaises(ProviderError) as raised:
                self.discover()
            self.assertEqual(raised.exception.kind, kind)
        self.provider.repository_error = None
        def fail_list(): raise OSError("test-owned Project storage failure")
        self.project_repository.list = fail_list
        with self.assertRaises(OSError): self.discover()

    def test_missing_account_binding_credential_and_revoked_authorization_do_not_list_repositories(self):
        with self.assertRaises(FlowError) as raised:
            self.discovery.discover(uuid4(), self.accounts, self.bindings, self.projects, transactions=NoopTransactions())
        self.assertEqual(raised.exception.code, "account_not_found")
        binding = self.bindings.rows.pop(self.account.uid)
        with self.assertRaises(FlowError) as raised: self.discover()
        self.assertEqual(raised.exception.code, "authorization_missing")
        self.bindings.rows[self.account.uid] = binding
        self.store.records.clear()
        with self.assertRaises(FlowError): self.discover()
        self.store.records[binding.credential_key] = self.provider.tokens
        self.provider.user_error = ProviderError("revoked")
        with self.assertRaises(ProviderError): self.discover()
        self.assertEqual(self.provider.repository_calls, [])

    def test_existing_refresh_capability_is_reused_once_with_stable_binding_uid(self):
        binding = self.bindings.get(self.account.uid)
        self.store.records[binding.credential_key] = replace(self.provider.tokens, expires_at=self.clock()-1)
        self.discover()
        self.assertEqual(self.provider.refreshes, 1)
        self.assertEqual(self.bindings.get(self.account.uid).uid, binding.uid)
        self.assertEqual(self.provider.repository_calls[0][0], "fixture-rotated-access")
        self.discover()
        self.assertEqual(self.provider.refreshes, 1)

    def test_reconnect_and_same_reference_rotation_invalidate_inflight_context(self):
        binding = self.bindings.get(self.account.uid)
        def rotate_same_reference():
            self.store.records[binding.credential_key] = replace(self.provider.tokens, access_token="fixture-new-generation")
        self.provider.on_repositories = rotate_same_reference
        with self.assertRaises(FlowError): self.discover()
        self.store.records[binding.credential_key] = self.provider.tokens
        self.provider.on_repositories = lambda: self.bindings.save(replace(binding, credential_key=str(uuid4())))
        with self.assertRaises(FlowError): self.discover()

    def test_changed_registered_owner_is_not_accepted_from_stale_context(self):
        original = self.accounts_repository.rows[self.account.uid]
        self.provider.on_repositories = lambda: self.accounts_repository.rows.update({original.uid: replace(original, github_id=999)})
        with self.assertRaises(FlowError): self.discover()

    def test_inconsistent_owner_or_duplicate_provider_ids_are_errors(self):
        row = self.provider.repository_rows[0]
        for rows in ((replace(row, github_owner_id=999),), (row, row)):
            self.provider.repository_rows = rows
            with self.subTest(rows=rows), self.assertRaises(ProviderError): self.discover()

    def test_elapsed_budget_checked_after_final_empty_response_authorization_and_classification(self):
        self.provider.repository_rows = ()
        self.provider.on_repositories = lambda: self.clock.advance(46)
        with self.assertRaises(ProviderError): self.discover()
        self.provider.on_repositories = None
        self.provider.repository_calls.clear()
        self.provider.on_user = lambda: self.clock.advance(46)
        with self.assertRaises(ProviderError): self.discover()
        self.assertEqual(self.provider.repository_calls, [])
        self.provider.on_user = None
        original = self.project_repository.list
        def slow_list():
            self.clock.advance(46)
            return original()
        self.project_repository.list = slow_list
        with self.assertRaises(ProviderError): self.discover()

    def test_native_metadata_is_frozen_slotted_and_json_ids_are_lossless_decimal_strings(self):
        row = replace(self.provider.repository_rows[0], github_repository_id=2**63-1, github_owner_id=100)
        self.provider.repository_rows = (row,)
        with self.assertRaises(FrozenInstanceError): row.name = "Changed"
        self.assertFalse(hasattr(row, "__dict__"))
        self.assertFalse(hasattr(row, "uid"))
        selected = self.discover()[0]
        self.assertIs(type(selected.github_repository_id), int)
        self.assertEqual(selected.model_dump(mode="json")["github_repository_id"], "9223372036854775807")
        self.assertEqual(selected.model_dump(mode="json")["github_owner_id"], "100")

    def test_protected_store_failure_and_expired_tokens_are_not_empty_success(self):
        self.store.fail_get = True
        with self.assertRaises(CredentialError): self.discover()
        self.store.fail_get = False
        binding = self.bindings.get(self.account.uid)
        self.store.records[binding.credential_key] = replace(self.provider.tokens, refresh_expires_at=self.clock()-1)
        with self.assertRaises(FlowError): self.discover()


class RepositoryHttpTests(unittest.TestCase):
    def setUp(self):
        self.owner = GithubOwner(11, 100, "synthetic-user", "user")
        self.clock = Clock()

    def row(self, uid=1, **changes):
        return dict(id=uid, owner=dict(id=100, login="synthetic-user", type="User"), name=f"repo-{uid}", full_name=f"synthetic-user/repo-{uid}", description=None, private=False, archived=False) | changes

    def provider(self, *responses):
        self.opener = Opener(*responses)
        return GithubAuthorization("Iv-fixture", "synthetic-lighthouse", opener=self.opener, now=self.clock, monotonic=self.clock)

    def test_installation_user_endpoint_paginated_exact_ids_and_description_normalization(self):
        next_link = '<https://api.github.com/user/installations/11/repositories?per_page=100&page=2>; rel="next"'
        provider = self.provider(Response({"total_count":2,"repositories":[self.row(9007199254740993, private=True)]}, {"Link":next_link}), Response({"total_count":2,"repositories":[self.row(2**63-1, archived=True)]}))
        rows = provider.repositories("fixture-access", self.owner)
        self.assertEqual([row.github_repository_id for row in rows], [9007199254740993,2**63-1])
        self.assertEqual(rows[0].description, "")
        self.assertTrue(rows[0].private)
        self.assertTrue(rows[1].archived)
        for number,(request,timeout) in enumerate(self.opener.requests,1):
            self.assertEqual(request.full_url,f"https://api.github.com/user/installations/11/repositories?per_page=100&page={number}")
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.get_header("Authorization"), "Bearer fixture-access")
            self.assertNotIn("fixture-access", request.full_url)
            self.assertLessEqual(timeout,10)

    def test_complete_empty_response_succeeds(self):
        self.assertEqual(self.provider(Response({"total_count":0,"repositories":[]})).repositories("fixture",self.owner),())

    def test_malformed_metadata_and_owner_evidence_reject_the_complete_result(self):
        changes = [dict(id=value) for value in (None,True,0,-1,1.0,"1",2**63)]
        changes += [dict(owner={"id":999,"login":"other","type":"User"}),dict(owner={"id":100,"login":"synthetic-user","type":"Organization"}),dict(full_name="other/repo"),dict(private=1),dict(archived=None),dict(description=False),dict(owner=None)]
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ProviderError) as raised:
                self.provider(Response({"total_count":1,"repositories":[self.row(**change)]})).repositories("fixture",self.owner)
            self.assertEqual(raised.exception.kind,"invalid_response")

    def test_invalid_counts_duplicate_ids_and_incomplete_pages_are_not_success(self):
        for body in ({"total_count":True,"repositories":[]},{"total_count":-1,"repositories":[]},{"total_count":1,"repositories":{}},{"total_count":2,"repositories":[self.row(),self.row()]},{"total_count":2,"repositories":[self.row()]},{"total_count":0,"repositories":[self.row()]}):
            with self.subTest(body=body),self.assertRaises(ProviderError):
                self.provider(Response(body)).repositories("fixture",self.owner)

    def test_unsafe_malformed_duplicate_and_non_forward_links_are_rejected(self):
        urls = ["https://untrusted.example/user/installations/11/repositories?per_page=100&page=2", "https://api.github.com/user/installations/22/repositories?per_page=100&page=2", "https://api.github.com/user/installations/11/repositories?per_page=100&page=1", "https://api.github.com/user/installations/11/repositories?per_page=100&page=2&extra=", "https://api.github.com/user/installations/11/repositories?per_page=100&page=2#fragment"]
        links = [f'<{url}>; rel="next"' for url in urls] + ['malformed', '<https://api.github.com/user/installations/11/repositories?per_page=100&page=2>; rel="next", <https://api.github.com/user/installations/11/repositories?per_page=100&page=2>; rel="next"']
        for link in links:
            with self.subTest(link=link),self.assertRaises(ProviderError):
                self.provider(Response({"total_count":2,"repositories":[self.row()]},{"Link":link})).repositories("fixture",self.owner)
            self.assertEqual(len(self.opener.requests),1)

    def test_changed_page_total_and_page_cap_never_return_truncated_lists(self):
        link = '<https://api.github.com/user/installations/11/repositories?per_page=100&page=2>; rel="next"'
        with self.assertRaises(ProviderError):
            self.provider(Response({"total_count":2,"repositories":[self.row()]},{"Link":link}),Response({"total_count":3,"repositories":[self.row(2)]})).repositories("fixture",self.owner)
        pages = [Response({"total_count":101,"repositories":[self.row(number)]},{"Link":f'<https://api.github.com/user/installations/11/repositories?per_page=100&page={number+1}>; rel="next"'}) for number in range(1,101)]
        with self.assertRaises(ProviderError) as raised:
            self.provider(*pages).repositories("fixture",self.owner)
        self.assertEqual(raised.exception.kind,"unavailable")
        self.assertEqual(len(self.opener.requests),100)

    def test_rate_limits_revocation_missing_installation_and_response_caps(self):
        for status,headers,kind in ((401,{},"revoked"),(403,{},"denied"),(404,{},"denied"),(429,{"Retry-After":"12"},"rate_limited"),(500,{},"unavailable")):
            error = HTTPError("https://api.github.com",status,"fixture",headers,io.BytesIO(b"fixture-only"))
            with self.subTest(status=status),self.assertRaises(ProviderError) as raised:
                self.provider(error).repositories("fixture",self.owner)
            self.assertEqual(raised.exception.kind,kind)
        with self.assertRaises(ProviderError):
            self.provider(Response(b"x"*1_048_577)).repositories("fixture",self.owner)

    def test_elapsed_budget_checked_after_final_empty_or_nonempty_response(self):
        for rows in ([],[self.row()]):
            provider = self.provider(Response({"total_count":len(rows),"repositories":rows}))
            original = self.opener.open
            def late(request,timeout):
                response = original(request,timeout)
                self.clock.advance(46)
                return response
            self.opener.open = late
            with self.assertRaises(ProviderError) as raised:
                provider.repositories("fixture",self.owner)
            self.assertEqual(raised.exception.kind,"unavailable")

"""Application rules with deterministic provider/clock and test-owned storage."""

from tests.transaction_fakes import MemoryTransactions

import unittest
from dataclasses import replace
from uuid import UUID, uuid4

from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.domain.repo_account import RepoAccount
from src.backend.services.models.repo_account import RepoAccountCreate
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.repo_account_service import RepoAccountService
from tests.github_fakes import Accounts, Bindings, Clock, Provider, Store, Timer


class GithubRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.clock, self.store = Clock(), Store()
        self.provider = Provider(self.clock)
        self.auth = GithubAuthorizationService(self.provider, self.store, now=self.clock, timer_factory=Timer)
        self.registration = RepoAccountRegistrationService(self.auth, self.store, now=self.clock)
        self.access = AccountAuthorizationService(self.provider, self.store, now=self.clock)
        repository = Accounts()
        self.transactions = MemoryTransactions(repository)
        self.accounts = RepoAccountService(repository, self.transactions)
        self.bindings = Bindings(self.accounts)
        self.transactions.repositories = (repository, self.bindings)

    def authorized(self):
        attempt = self.auth.start()["attempt_id"]
        self.clock.advance(5)
        self.assertEqual(self.auth.poll(attempt)["status"], "authorized")
        return attempt, self.auth.candidates(attempt)[0][0]

    def register(self):
        attempt, candidate = self.authorized()
        return self.registration.register(attempt, candidate, "Personal", self.accounts, self.bindings, transactions=self.transactions)

    def test_affected_fakes_reject_duplicate_local_record_identities(self):
        repository = Accounts()
        account = RepoAccount(uuid4(), 100, "synthetic", "user")
        repository.add(account)
        with self.assertRaises(ValueError):
            repository.add(replace(account, github_id=200))
        self.assertEqual(repository.get(account.uid), account)
        registered = self.register()
        binding = self.bindings.get(registered.account.uid)
        other = self.accounts.create(RepoAccountCreate(github_id=300, login="other", account_type="user"))
        with self.assertRaises(ValueError):
            self.bindings.save(replace(binding, repo_account_uid=other.uid))
        self.assertIsNone(self.bindings.get(other.uid))
        with self.assertRaises(LookupError):
            self.bindings.save(replace(binding, uid=uuid4(), repo_account_uid=uuid4()))
        self.assertEqual(self.bindings.get(registered.account.uid), binding)

    def test_start_public_state_keeps_private_codes_and_tokens_backend_only(self):
        state = self.auth.start()
        self.assertEqual(state["user_code"], "ABCD-EFGH")
        self.assertEqual(state["verification_uri"], "https://github.com/login/device")
        self.assertFalse(state["can_save"])
        self.assertNotIn("fixture-private-device", str(state))
        self.assertNotIn("fixture-private-device", repr(self.auth._attempts))
        self.assertEqual(self.provider.exchanges, 0)

    def test_poll_interval_pending_and_slow_down(self):
        attempt = self.auth.start()["attempt_id"]
        self.auth.poll(attempt)
        self.assertEqual(self.provider.exchanges, 0)
        self.clock.advance(5)
        self.provider.exchange_error = ProviderError("pending")
        self.assertEqual(self.auth.poll(attempt)["status"], "pending")
        self.auth.poll(attempt)
        self.assertEqual(self.provider.exchanges, 1)
        self.clock.advance(5)
        self.provider.exchange_error = ProviderError("slow_down", 10)
        self.assertEqual(self.auth.poll(attempt)["next_poll_in"], 10)
        self.clock.advance(9)
        self.auth.poll(attempt)
        self.assertEqual(self.provider.exchanges, 2)
        self.clock.advance(1)
        self.provider.exchange_error = None
        self.assertEqual(self.auth.poll(attempt)["status"], "authorized")

    def test_network_rate_limits_are_bounded_and_do_not_spin(self):
        for error in (ProviderError("unavailable"), ProviderError("rate_limited", 60)):
            with self.subTest(kind=error.kind):
                attempt = self.auth.start()["attempt_id"]
                self.clock.advance(5)
                self.provider.exchange_error = error
                state = self.auth.poll(attempt)
                self.assertEqual(state["status"], "pending")
                self.assertGreaterEqual(state["next_poll_in"], 10)
                calls = self.provider.exchanges
                self.auth.poll(attempt)
                self.assertEqual(self.provider.exchanges, calls)
                self.clock.advance(901)
                self.assertEqual(self.auth.status(attempt)["status"], "expired")

    def test_denied_invalid_and_expired_provider_results_discard_secrets(self):
        for kind, status in (("denied", "denied"), ("invalid", "failed"), ("expired", "expired"), ("invalid_response", "failed")):
            with self.subTest(kind=kind):
                attempt = self.auth.start()["attempt_id"]
                self.clock.advance(5)
                self.provider.exchange_error = ProviderError(kind)
                self.assertEqual(self.auth.poll(attempt)["status"], status)
                self.assertIsNone(self.auth._attempts[attempt].grant)
                self.assertIsNone(self.auth._attempts[attempt].tokens)

    def test_cancel_pending_or_authorized_discards_temporary_state_and_blocks_save(self):
        for ready in (False, True):
            attempt, candidate = self.authorized() if ready else (self.auth.start()["attempt_id"], "forged")
            self.assertEqual(self.auth.cancel(attempt)["status"], "cancelled")
            self.assertIsNone(self.auth._attempts[attempt].tokens)
            with self.assertRaises(FlowError):
                self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(self.accounts.list(), ())

    def test_one_shot_timer_clears_secrets_without_network_polling(self):
        attempt, _ = self.authorized()
        timer = self.auth._attempts[attempt].timer
        self.clock.advance(900)
        timer.function(*timer.args)
        self.assertTrue(timer.cancelled)
        self.assertEqual(self.auth.status(attempt)["status"], "expired")
        self.assertIsNone(self.auth._attempts[attempt].tokens)
        self.assertEqual(self.provider.exchanges, 1)

    def test_transient_verification_failure_resumes_without_reexchanging_consumed_device_code(self):
        attempt = self.auth.start()["attempt_id"]
        self.clock.advance(5)
        self.provider.user_error = ProviderError("unavailable")
        self.assertEqual(self.auth.poll(attempt)["status"], "pending")
        self.clock.advance(10)
        self.provider.user_error = None
        self.assertEqual(self.auth.poll(attempt)["status"], "authorized")
        self.assertEqual(self.provider.exchanges, 1)

    def test_cancel_during_provider_call_rejects_late_results(self):
        attempt = self.auth.start()["attempt_id"]
        self.clock.advance(5)
        self.provider.on_user = lambda: self.auth.cancel(attempt)
        with self.assertRaises(FlowError): self.auth.poll(attempt)
        self.assertEqual(self.auth.status(attempt)["status"], "cancelled")
        self.assertIsNone(self.auth._attempts[attempt].tokens)

    def test_empty_installations_and_candidate_refresh_invalidates_old_generation(self):
        attempt, candidate = self.authorized()
        refreshed = self.auth.candidates(attempt, refresh=True)
        self.assertNotIn(candidate, [key for key, _ in refreshed])
        with self.assertRaises(FlowError):
            self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.provider.installations = ()
        self.assertEqual(self.auth.candidates(attempt, refresh=True), ())
        self.assertEqual(self.auth.status(attempt)["installation_url"], "https://github.com/apps/synthetic-lighthouse/installations/new")

    def test_successful_explicit_selection_translates_existing_service_and_separate_user_binding(self):
        result = self.register()
        self.assertFalse(result.already_registered)
        self.assertEqual(len(self.accounts.list()), 1)
        self.assertEqual(result.account.github_id, 100)
        self.assertEqual(result.account.label, "Personal")
        binding = self.bindings.get(result.account.uid)
        self.assertEqual((binding.github_user_id, binding.github_app_id, binding.installation_id), (10, 8, 11))
        self.assertEqual(self.store.get(binding.credential_key), self.provider.tokens)
        self.assertNotIn("access_token", result.account.model_dump())

    def test_duplicate_identity_reconnects_with_new_ref_without_metadata_overwrite(self):
        first = self.register()
        old = self.bindings.get(first.account.uid)
        self.provider.installations = (replace(self.provider.installations[0], login="renamed"),)
        attempt, candidate = self.authorized()
        second = self.registration.register(attempt, candidate, "Different label", self.accounts, self.bindings, transactions=self.transactions)
        self.assertTrue(second.already_registered)
        self.assertEqual(first.account, second.account)
        current = self.bindings.get(first.account.uid)
        self.assertEqual(current.uid, old.uid)
        self.assertNotEqual(current.uid, first.account.uid)
        self.assertEqual(current.uid.version, 7)
        self.assertNotEqual(old.credential_key, current.credential_key)
        self.assertEqual(UUID(current.credential_key).version, 4)
        self.assertIsNone(self.store.get(old.credential_key))
        self.assertEqual(len(self.accounts.list()), 1)

    def test_lost_response_replay_is_same_result_and_cannot_save_other_candidate(self):
        attempt, candidate = self.authorized()
        other = self.auth.candidates(attempt)[1][0]
        result = self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(self.registration.register(attempt, candidate, "changed", self.accounts, self.bindings, transactions=self.transactions), result)
        with self.assertRaises(FlowError):
            self.registration.register(attempt, other, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(len(self.store.records), 1)

    def test_conflicting_stored_type_is_preserved_but_not_reported_as_authorized(self):
        original = self.accounts.create(RepoAccountCreate(github_id=100, login="stored-org", account_type="organization"))
        attempt, candidate = self.authorized()
        with self.assertRaises(FlowError) as error:
            self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(error.exception.code, "metadata_conflict")
        self.assertEqual(self.accounts.get(original.uid), original)
        self.assertIsNone(self.bindings.get(original.uid))
        self.assertEqual(self.store.records, {})

    def test_forged_cross_attempt_expired_and_changed_provider_evidence_rejected(self):
        attempt, candidate = self.authorized()
        other, _ = self.authorized()
        for selected_attempt, selected_candidate in ((attempt, "forged"), (other, candidate)):
            with self.assertRaises(FlowError):
                self.registration.register(selected_attempt, selected_candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.provider.identity = replace(self.provider.identity, id=999)
        with self.assertRaises(FlowError): self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(self.accounts.list(), ())
        attempt, candidate = self.authorized()
        self.clock.advance(900)
        with self.assertRaises(FlowError): self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)

    def test_credential_failure_prevents_metadata_creation(self):
        attempt, candidate = self.authorized()
        self.store.fail_put = True
        with self.assertRaises(CredentialError): self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(self.accounts.list(), ())
        self.assertEqual(self.store.records, {})

    def test_binding_failure_rolls_back_new_metadata_and_retry_creates_atomically(self):
        attempt, candidate = self.authorized()
        self.bindings.fail_save = True
        with self.assertRaises(OSError): self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(len(self.accounts.list()), 0)
        self.assertEqual(self.store.records, {})
        self.assertEqual(self.bindings.rows, {})
        self.bindings.fail_save = False
        result = self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertFalse(result.already_registered)
        self.assertEqual(len(self.accounts.list()), 1)

    def test_failed_reconnection_preserves_previous_binding_and_secret(self):
        first = self.register()
        previous = self.bindings.get(first.account.uid)
        self.bindings.fail_save = True
        attempt, candidate = self.authorized()
        with self.assertRaises(OSError): self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(self.bindings.get(first.account.uid), previous)
        self.assertEqual(list(self.store.records), [previous.credential_key])

    def test_lost_binding_ack_is_recovered_by_actual_readback(self):
        self.transactions.lose_commit_ack = True
        result = self.register()
        self.assertEqual(self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)["state"], "completed")

    def test_unknown_binding_outcome_freezes_attempt_and_cannot_share_refresh_pair_with_another_owner(self):
        attempt, candidate = self.authorized()
        other = self.auth.candidates(attempt)[1][0]
        original_save = self.bindings.save
        def unknown_save(binding):
            original_save(binding)
            self.bindings.fail_get = True
            self.transactions.lose_commit_ack = True
        self.bindings.save = unknown_save
        with self.assertRaises(FlowError) as error:
            self.registration.register(attempt, candidate, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(error.exception.code, "registration_uncertain")
        self.bindings.fail_get = False
        self.assertEqual(self.auth.status(attempt)["status"], "failed")
        with self.assertRaises(FlowError):
            self.registration.register(attempt, other, "", self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(len(self.accounts.list()), 1)
        self.assertEqual(len(self.store.records), 1)

    def test_missing_revoked_expired_and_unavailable_authorization_states(self):
        result = self.register()
        binding = self.bindings.get(result.account.uid)
        self.assertEqual(self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)["state"], "completed")
        self.provider.user_error = ProviderError("unavailable")
        self.assertEqual(self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)["state"], "unavailable")
        self.provider.user_error = ProviderError("revoked")
        self.assertEqual(self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)["state"], "attention")
        self.provider.user_error = None
        self.store.records[binding.credential_key] = replace(self.provider.tokens, refresh_expires_at=self.clock() - 1)
        self.assertEqual(self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)["state"], "attention")
        self.store.records.clear()
        self.assertEqual(self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)["state"], "attention")

    def test_refresh_rotation_is_secured_before_success(self):
        result = self.register()
        binding = self.bindings.get(result.account.uid)
        self.store.records[binding.credential_key] = replace(self.provider.tokens, expires_at=self.clock() - 1)
        state = self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(state["state"], "completed")
        self.assertEqual(self.provider.refreshes, 1)
        self.assertEqual(self.store.get(binding.credential_key).refresh_token, "fixture-rotated-refresh")
        self.assertEqual(self.bindings.get(result.account.uid).refresh_state, "ready")

    def test_failed_rotation_requires_reconnect_and_does_not_retry_old_refresh_pair(self):
        result = self.register()
        binding = self.bindings.get(result.account.uid)
        self.store.records[binding.credential_key] = replace(self.provider.tokens, expires_at=self.clock() - 1)
        self.store.fail_put = True
        self.assertEqual(self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)["state"], "attention")
        self.assertEqual(self.bindings.get(result.account.uid).refresh_state, "attention")
        self.store.fail_put = False
        self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)
        self.assertEqual(self.provider.refreshes, 1)

    def test_refresh_claim_rereads_a_pair_rotated_by_another_process(self):
        result = self.register()
        binding = self.bindings.get(result.account.uid)
        self.store.records[binding.credential_key] = replace(self.provider.tokens, expires_at=self.clock() - 1)
        original_get = self.store.get
        first = True
        def racing_get(key):
            nonlocal first
            value = original_get(key)
            if first:
                first = False
                self.store.records[key] = replace(self.provider.tokens, refresh_token="fixture-another-process-rotation")
            return value
        self.store.get = racing_get
        self.assertEqual(self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)["state"], "completed")
        self.assertEqual(self.provider.refreshes, 0)
        self.assertEqual(self.bindings.get(result.account.uid).refresh_state, "ready")

    def test_late_refresh_cannot_overwrite_new_reconnection_binding(self):
        result = self.register()
        old = self.bindings.get(result.account.uid)
        self.store.records[old.credential_key] = replace(self.provider.tokens, expires_at=self.clock() - 1)
        replacement = replace(old, credential_key=str(uuid4()))
        self.provider.on_refresh = lambda: self.bindings.save(replacement)
        self.assertEqual(self.access.check(result.account.uid, self.accounts, self.bindings, transactions=self.transactions)["state"], "attention")
        self.assertEqual(self.bindings.get(result.account.uid), replacement)
        self.assertIsNone(self.store.get(old.credential_key))

    def test_unconfigured_or_unavailable_credential_store_cannot_start(self):
        unconfigured = GithubAuthorizationService(None, self.store, now=self.clock, timer_factory=Timer)
        with self.assertRaises(FlowError): unconfigured.start()
        self.store.available = False
        with self.assertRaises(FlowError): self.auth.start()


if __name__ == "__main__": unittest.main()

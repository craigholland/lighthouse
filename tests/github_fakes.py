"""Deterministic, test-owned dependencies; never live GitHub credentials."""

from dataclasses import replace
from uuid import UUID

from src.backend.domain.errors.github import CredentialError
from src.backend.domain.github.authorization import DeviceGrant, GithubTokens
from src.backend.domain.github.identity import GithubApp, GithubOwner, GithubUser
from src.backend.domain.github.repository import GithubRepository


class Clock:
    def __init__(self): self.value = 100_000.0
    def __call__(self): return self.value
    def advance(self, seconds): self.value += seconds


class Timer:
    def __init__(self, interval, function, args=()):
        self.interval, self.function, self.args, self.daemon = interval, function, args, False
        self.cancelled = False
    def start(self): pass
    def cancel(self): self.cancelled = True


class Provider:
    def __init__(self, clock):
        self.clock = clock
        self.app = GithubApp(8, "Iv-fixture", "synthetic-lighthouse")
        self.identity = GithubUser(10, "synthetic-authorizer")
        self.installations = (GithubOwner(11, 100, "synthetic-user", "user"), GithubOwner(22, 200, "synthetic-org", "organization"))
        self.tokens = GithubTokens("fixture-access-secret", "fixture-refresh-secret", clock() + 28_800, clock() + 15_897_600)
        self.exchanges, self.refreshes, self.users = 0, 0, 0
        self.exchange_error = None
        self.user_error = None
        self.refresh_error = None
        self.on_user = None
        self.on_refresh = None
        self.repository_rows = (GithubRepository(101, 100, "sample", "synthetic-user/sample", "", False, False),)
        self.repository_calls = []
        self.repository_error = None
        self.on_repositories = None
    def application(self): return self.app
    def begin(self): return DeviceGrant("fixture-private-device", "ABCD-EFGH", "https://github.com/login/device", 900, 5)
    def exchange(self, device_code):
        self.exchanges += 1
        if self.exchange_error: raise self.exchange_error
        return self.tokens
    def user(self, access_token):
        self.users += 1
        if self.on_user: self.on_user()
        if self.user_error: raise self.user_error
        return self.identity
    def owners(self, access_token, app_id): return self.installations
    def repositories(self, access_token, owner):
        self.repository_calls.append((access_token, owner))
        if self.on_repositories: self.on_repositories()
        if self.repository_error: raise self.repository_error
        return self.repository_rows
    def refresh(self, refresh_token):
        self.refreshes += 1
        if self.on_refresh: self.on_refresh()
        if self.refresh_error: raise self.refresh_error
        return replace(self.tokens, access_token="fixture-rotated-access", refresh_token="fixture-rotated-refresh", expires_at=self.clock() + 28_800)


class Store:
    available = True
    def __init__(self):
        self.records = {}
        self.fail_put = self.fail_get = self.fail_delete = False
    def put(self, key, tokens):
        if self.fail_put: raise CredentialError("fixture write failure")
        self.records[key] = tokens
    def get(self, key):
        if self.fail_get: raise CredentialError("fixture read failure")
        return self.records.get(key)
    def delete(self, key):
        if self.fail_delete: raise CredentialError("fixture cleanup failure")
        self.records.pop(key, None)


class Accounts:
    def __init__(self): self.rows = {}
    def add(self, account):
        if account.uid in self.rows or any(row.github_id == account.github_id for row in self.rows.values()):
            raise ValueError("duplicate")
        self.rows[account.uid] = account
    def get(self, repo_account_uid): return self.rows.get(repo_account_uid)
    def list(self): return tuple(self.rows.values())


class Bindings:
    def __init__(self, accounts):
        self.accounts = accounts
        self.rows = {}
        self.fail_save = self.lost_ack = self.fail_get = False
    def get(self, repo_account_uid):
        if self.fail_get: raise OSError("fixture binding unavailable")
        return self.rows.get(repo_account_uid)
    def save(self, binding):
        if self.fail_save: raise OSError("fixture binding save failed")
        if self.accounts.get(binding.repo_account_uid) is None:
            raise LookupError("missing owner")
        existing = self.rows.get(binding.repo_account_uid)
        if existing is not None and existing.uid != binding.uid:
            raise ValueError("binding identity cannot change")
        if any(row.uid == binding.uid and row.repo_account_uid != binding.repo_account_uid for row in self.rows.values()):
            raise ValueError("duplicate binding identity")
        self.rows[binding.repo_account_uid] = replace(binding, refresh_state="ready")
        if self.lost_ack: raise OSError("fixture binding acknowledgement lost")
    def claim_refresh(self, repo_account_uid, key):
        binding = self.rows.get(repo_account_uid)
        if binding and binding.credential_key == key and binding.refresh_state == "ready":
            self.rows[repo_account_uid] = replace(binding, refresh_state="refreshing")
            return True
        return False
    def finish_refresh(self, repo_account_uid, key, *, succeeded):
        binding = self.rows.get(repo_account_uid)
        if binding and binding.credential_key == key and binding.refresh_state == "refreshing":
            self.rows[repo_account_uid] = replace(binding, refresh_state="ready" if succeeded else "attention")
            return True
        return False

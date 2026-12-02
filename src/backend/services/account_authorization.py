"""Verify persistent account access and reuse the existing guarded refresh policy.

Provider and protected-store capabilities are injected directly. Device attempts
and persistent registration do not serve as dependency containers for this owner.
"""

import threading
import time
from uuid import UUID

from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.domain.github.authorization import VerifiedAccountAccess
from src.backend.services.contracts.authorization_binding_repository import AuthorizationBindingRepository
from src.backend.services.contracts.credential_store import CredentialStore
from src.backend.services.contracts.github_provider import GithubProvider
from src.backend.services.contracts.owner_mutation_authority import OwnerMutationAuthority
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.repo_account_service import RepoAccountService


class AccountAuthorizationService:
    """Own current App/user/installation checks and secure retained-generation reuse.

    Refresh claims remain durable per binding; metadata/vault commits remain separate.
    The per-process check guard preserves UI check semantics, not a global network
    lock. Provider socket/cancellation limits and uncertain-rotation recovery remain.
    """

    def __init__(self, provider: GithubProvider | None, credentials: CredentialStore, *, now=time.time):
        """Retain explicit provider/store/epoch-clock dependencies without I/O."""
        self._provider = provider
        self._credentials = credentials
        self._now = now
        self._checks_lock = threading.Lock()
        self._checks: set[UUID] = set()

    def authorize(self, repo_account_uid: UUID, accounts: RepoAccountService, bindings: AuthorizationBindingRepository, *, transactions: TransactionManager, owner_fence: OwnerMutationAuthority | None = None) -> VerifiedAccountAccess:
        """Establish fresh applicable access, securely refreshing only when permitted.

        Args:
            repo_account_uid: Selected registered owner's local UUID.
            accounts: Request-owned account metadata service.
            bindings: Request-owned non-secret binding/refresh capability.
            transactions: Explicit shared boundary; no provider/store call runs inside it.

        Returns:
            Backend-only evidence with the current protected token generation.

        Raises:
            FlowError: Account, authorization or generation is missing/inconsistent.
            CredentialError: Protected retention cannot be established.
            ProviderError: Current provider verification/rotation fails.

        Storage failures propagate. Claim, reread, rotation/readback and completion
        preserve existing semantics: a late result never overwrites a reconnect,
        uncertain rotation requires attention, and no blind refresh retry occurs.
        """
        with transactions.transaction():
            account = accounts.get(repo_account_uid)
            if account is None:
                raise FlowError("account_not_found")
            binding = bindings.get(repo_account_uid)
            if binding is None:
                raise FlowError("authorization_missing")
        store, provider = self._credentials, self._provider
        if provider is None:
            raise FlowError("unconfigured")
        if not store.available:
            raise FlowError("credential_store")
        if binding.refresh_state != "ready":
            raise FlowError("reconnect")
        app = provider.application()
        if app.client_id != binding.client_id or app.id != binding.github_app_id:
            raise FlowError("reconnect")
        tokens = store.get(binding.credential_key)
        if tokens is None or tokens.refresh_expires_at <= self._now():
            raise FlowError("reconnect")
        if tokens.expires_at <= self._now() + 30:
            control = owner_fence.prepare_final() if owner_fence else None
            with transactions.transaction():
                if owner_fence:
                    owner_fence.require_final(control)
                claimed = bindings.claim_refresh(repo_account_uid, binding.credential_key)
            if not claimed:
                raise FlowError("reconnect")
            try:
                current_tokens = store.get(binding.credential_key)
                if current_tokens is None or current_tokens.refresh_expires_at <= self._now():
                    raise FlowError("reconnect")
                if current_tokens.expires_at <= self._now() + 30:
                    rotated = provider.refresh(current_tokens.refresh_token)
                    store.put(binding.credential_key, rotated)
                    if store.get(binding.credential_key) != rotated:
                        raise CredentialError("Rotated credential retention failed")
                else:
                    rotated = current_tokens
                control = owner_fence.prepare_final() if owner_fence else None
                with transactions.transaction():
                    if owner_fence:
                        owner_fence.require_final(control)
                    finished = bindings.finish_refresh(repo_account_uid, binding.credential_key, succeeded=True)
                if not finished:
                    store.delete(binding.credential_key)
                    raise FlowError("reconnect")
                tokens = rotated
            except Exception:
                with transactions.transaction():
                    bindings.finish_refresh(repo_account_uid, binding.credential_key, succeeded=False)
                raise
        user = provider.user(tokens.access_token)
        owners = provider.owners(tokens.access_token, app.id)
        owner = next((row for row in owners if row.installation_id == binding.installation_id and row.github_id == account.github_id and row.account_type == account.account_type), None)
        if owner is None or user.id != binding.github_user_id:
            raise FlowError("reconnect")
        access = VerifiedAccountAccess(binding, owner, tokens)
        self.ensure_current(access, accounts, bindings, transactions=transactions)
        return access

    def ensure_current(self, access: VerifiedAccountAccess, accounts: RepoAccountService, bindings: AuthorizationBindingRepository, *, transactions: TransactionManager) -> None:
        """Reject changed binding identity/metadata, protected generation or expired evidence.

        Call after provider work and immediately before persistence. This is a local
        generation check, not an atomic transaction with GitHub/vault or a permanent
        access guarantee. Protected values remain backend-only and are never logged.

        Raises:
            FlowError: Reconnect, refresh or expiry invalidated the operation's context.
            CredentialError: The exact bound protected entry cannot be read.
        """
        self.ensure_database_current(access, accounts, bindings, transactions=transactions)
        if self._credentials.get(access.binding.credential_key) != access.tokens:
            raise FlowError("reconnect")

    def ensure_database_current(self, access: VerifiedAccountAccess, accounts: RepoAccountService, bindings: AuthorizationBindingRepository, *, transactions: TransactionManager) -> None:
        """Check only database generation/expiry, joining a final mutation scope if present.

        The binding repository locks existing state until outer exit. Protected
        readback belongs to ensure_current outside the final write transaction;
        provider/vault/database operations still cannot be made jointly atomic.
        """
        with transactions.transaction():
            current = bindings.get(access.binding.repo_account_uid)
            account = accounts.get(access.binding.repo_account_uid)
            if account is None or account.github_id != access.owner.github_id or account.account_type != access.owner.account_type or current != access.binding or current.refresh_state != "ready" or access.tokens.expires_at <= self._now() or access.tokens.refresh_expires_at <= self._now():
                raise FlowError("reconnect")

    def check(self, repo_account_uid: UUID, accounts: RepoAccountService, bindings: AuthorizationBindingRepository, *, transactions: TransactionManager, owner_fence: OwnerMutationAuthority | None = None) -> dict:
        """Return the existing public check outcomes after current verification.

        Missing account propagates; metadata-only is not_checked, provider outages
        unavailable and unusable credentials/access attention. One overlapping UI
        check returns not_checked without duplicating work; the guard always releases.
        Other storage failures propagate to the delivery boundary.
        """
        with self._checks_lock:
            if repo_account_uid in self._checks:
                return {"state": "not_checked", "message": "An authorization check is already running.", "checked_at": None}
            self._checks.add(repo_account_uid)
        try:
            try:
                options = {"owner_fence": owner_fence} if owner_fence else {}
                self.authorize(repo_account_uid, accounts, bindings, transactions=transactions, **options)
                return {"state": "completed", "message": "Authorization completed: GitHub access was checked successfully.", "checked_at": self._now()}
            except ProviderError as error:
                if error.kind in ("unavailable", "rate_limited"):
                    return {"state": "unavailable", "message": "GitHub is unavailable or rate limited. Authorization was not confirmed.", "checked_at": None}
                return {"state": "attention", "message": "Authorization requires attention. Connect GitHub again.", "checked_at": None}
            except FlowError as error:
                if error.code == "account_not_found":
                    raise
                if error.code == "authorization_missing":
                    return {"state": "not_checked", "message": "Only account metadata is stored. Connect GitHub to authorize this account.", "checked_at": None}
                return {"state": "attention", "message": "Authorization requires attention. Check protected storage or connect GitHub again.", "checked_at": None}
            except CredentialError:
                return {"state": "attention", "message": "Authorization requires attention. Check protected storage or connect GitHub again.", "checked_at": None}
        finally:
            with self._checks_lock:
                self._checks.remove(repo_account_uid)

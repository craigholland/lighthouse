"""Coordinate verified owner registration and protected credential recovery.

Account metadata, binding persistence and the vault are separate capabilities;
there is deliberately no distributed transaction or hidden infrastructure lookup.
"""

import threading
import time
from uuid import UUID, uuid4

from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.domain.github.authorization import AuthorizationBinding
from src.backend.services.contracts.authorization_binding_repository import AuthorizationBindingRepository
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.models.registration import RegistrationResult
from src.backend.services.models.repo_account import RepoAccountCreate
from src.backend.services.repo_account_service import RepoAccountService


class RepoAccountRegistrationService:
    """Own explicit one-owner Save, binding-only reconnect and current access checks.

    Authorization supplies fresh evidence; RepoAccountService owns metadata and
    injected binding/store capabilities own retention. Vault readback precedes
    reported success, while uncertain commits are reconciled conservatively.
    A process-local set limits overlapping checks per account; durable refresh
    claims coordinate rotation across processes, not every operation or restart.
    """

    def __init__(self, authorization: GithubAuthorizationService, *, now=time.time):
        """Retain workflow ownership and initialize an empty per-process check guard.

        Args:
            authorization: Attempt/evidence service exposing provider and protected store.
            now: Unix-epoch seconds source for checks and token-expiry decisions.

        Construction opens no database, accesses no vault entry and starts no work.
        """
        self.authorization = authorization
        self._now = now
        self._checks_lock = threading.Lock()
        self._checks: set[UUID] = set()

    def register(self, attempt_id: str, candidate_id: str, label: str, accounts: RepoAccountService, bindings: AuthorizationBindingRepository) -> RegistrationResult:
        """Persist one fresh selected owner and its protected authorization association.

        Args:
            attempt_id: Live authorization or retained matching replay identifier.
            candidate_id: Explicit opaque selection from that attempt.
            label: Optional creation label; duplicate metadata is preserved.
            accounts: Request-owned metadata service.
            bindings: Request-owned non-secret association repository.

        Returns:
            Persisted account output, duplicate flag, evidence timestamp and any old
            credential cleanup warning. Matching completed replay returns prior output.

        Raises:
            FlowError: Selection/conflicting metadata or uncertain persistence needs attention.
            CredentialError: Protected retention cannot be confirmed.

        A new vault reference is written/read back before metadata and binding writes.
        Metadata may remain after binding failure; retries reuse it. Ambiguous binding
        acknowledgement is read back, or freezes the attempt while retaining a
        potentially active credential. Reconnect commits the new binding before old
        credential cleanup. Stores are not jointly atomic; crashes can leave unused
        protected entries. Repository/provider failures can also propagate.
        """
        saved = self.authorization.saved_result(attempt_id, candidate_id)
        if saved is not None:
            return saved
        with self.authorization.selection(attempt_id, candidate_id) as evidence:
            key = str(uuid4())
            store = self.authorization.credentials
            keep_credential = False
            try:
                store.put(key, evidence.tokens)
                if store.get(key) != evidence.tokens:
                    raise CredentialError("Protected credential retention could not be confirmed")
                existing = next((row for row in accounts.list() if row.github_id == evidence.owner.github_id), None)
                already_registered = existing is not None
                if existing is None:
                    model = RepoAccountCreate(github_id=evidence.owner.github_id, login=evidence.owner.login, account_type=evidence.owner.account_type, label=label)
                    try:
                        existing = accounts.create(model)
                    except Exception:
                        # The UNIQUE constraint remains authoritative. A competing
                        # insert/uncertain acknowledgement is resolved by reading
                        # the actual row; unrelated failures still propagate.
                        existing = next((row for row in accounts.list() if row.github_id == evidence.owner.github_id), None)
                        if existing is None:
                            raise
                        already_registered = True
                if existing.account_type != evidence.owner.account_type:
                    raise FlowError("metadata_conflict")
                previous = bindings.get(existing.uid)
                binding = AuthorizationBinding(previous.uid if previous is not None else uuid4(), existing.uid, evidence.user.id, evidence.app.id, evidence.owner.installation_id, evidence.app.client_id, key, self._now())
                try:
                    bindings.save(binding)
                except Exception:
                    try:
                        actual = bindings.get(existing.uid)
                    except Exception:
                        keep_credential = True  # Commit outcome unknown: do not delete a potentially active secret.
                        self.authorization.uncertain(attempt_id)
                        raise FlowError("registration_uncertain") from None
                    if actual != binding:
                        raise
                keep_credential = True
                warning = ""
                if previous is not None:
                    try:
                        store.delete(previous.credential_key)
                    except CredentialError:
                        warning = "New authorization was retained, but previous protected credential cleanup requires attention."
                result = RegistrationResult(existing, already_registered, self._now(), warning)
                self.authorization.complete(attempt_id, candidate_id, result)
                return result
            except Exception:
                if not keep_credential:
                    try:
                        store.delete(key)
                    except CredentialError:
                        raise FlowError("credential_cleanup") from None
                raise

    def check(self, repo_account_uid: UUID, accounts: RepoAccountService, bindings: AuthorizationBindingRepository) -> dict:
        """Check current access, allowing only one in-process check per account at a time.

        Returns:
            A point-in-time public outcome; an overlapping check returns not_checked
            without duplicating provider/rotation work.

        The guard is always released on return/error. It is not a multi-process lock
        or a persisted health cache; the binding repository coordinates refresh claims.
        """
        with self._checks_lock:
            if repo_account_uid in self._checks:
                return {"state": "not_checked", "message": "An authorization check is already running.", "checked_at": None}
            self._checks.add(repo_account_uid)
        try:
            return self._check(repo_account_uid, accounts, bindings)
        finally:
            with self._checks_lock:
                self._checks.remove(repo_account_uid)

    def _check(self, repo_account_uid, accounts, bindings) -> dict:
        """Validate retained App/user/installation/owner access and refresh when required.

        Returns:
            completed with an epoch timestamp only after a successful current provider
            check; unbound metadata is not_checked, outages are unavailable, and lost
            credentials/access or uncertain rotation require attention.

        Raises:
            FlowError: The selected account does not exist.

        Refresh is claimed durably before re-reading the current protected generation.
        Rotated tokens are written/read back before the same reference/state claim is
        completed. A replaced binding is never overwritten by a late rotation result.
        A crash/uncertain refresh can leave attention/refreshing state requiring
        reconnection. Account/binding storage failures propagate to delivery; no live
        access is inferred merely from a row or native store availability.
        """
        account = accounts.get(repo_account_uid)
        if account is None:
            raise FlowError("account_not_found")
        binding = bindings.get(repo_account_uid)
        if binding is None:
            return {"state": "not_checked", "message": "Only account metadata is stored. Connect GitHub to authorize this account.", "checked_at": None}
        store = self.authorization.credentials
        try:
            if not self.authorization.configured or not store.available or binding.refresh_state != "ready":
                raise FlowError("reconnect")
            app = self.authorization.provider.application()
            if app.client_id != binding.client_id or app.id != binding.github_app_id:
                raise FlowError("reconnect")
            tokens = store.get(binding.credential_key)
            if tokens is None or tokens.refresh_expires_at <= self._now():
                raise FlowError("reconnect")
            if tokens.expires_at <= self._now() + 30:
                if not bindings.claim_refresh(repo_account_uid, binding.credential_key):
                    raise FlowError("reconnect")
                try:
                    # Another process may have rotated this same ref between our
                    # first read and claim. Never submit its obsolete refresh pair.
                    current_tokens = store.get(binding.credential_key)
                    if current_tokens is None or current_tokens.refresh_expires_at <= self._now():
                        raise FlowError("reconnect")
                    if current_tokens.expires_at <= self._now() + 30:
                        rotated = self.authorization.provider.refresh(current_tokens.refresh_token)
                        store.put(binding.credential_key, rotated)
                        if store.get(binding.credential_key) != rotated:
                            raise CredentialError("Rotated credential retention failed")
                    else:
                        rotated = current_tokens
                    if not bindings.finish_refresh(repo_account_uid, binding.credential_key, succeeded=True):
                        store.delete(binding.credential_key)  # A newer reconnection owns a different ref.
                        raise FlowError("reconnect")
                    tokens = rotated
                except Exception:
                    bindings.finish_refresh(repo_account_uid, binding.credential_key, succeeded=False)
                    raise
            user = self.authorization.provider.user(tokens.access_token)
            owners = self.authorization.provider.owners(tokens.access_token, app.id)
            current = bindings.get(repo_account_uid)
            if current is None or current.credential_key != binding.credential_key or current.refresh_state != "ready" or user.id != binding.github_user_id or not any(owner.installation_id == binding.installation_id and owner.github_id == account.github_id and owner.account_type == account.account_type for owner in owners):
                raise FlowError("reconnect")
            return {"state": "completed", "message": "Authorization completed: GitHub access was checked successfully.", "checked_at": self._now()}
        except ProviderError as error:
            if error.kind in ("unavailable", "rate_limited"):
                return {"state": "unavailable", "message": "GitHub is unavailable or rate limited. Authorization was not confirmed.", "checked_at": None}
            return {"state": "attention", "message": "Authorization requires attention. Connect GitHub again.", "checked_at": None}
        except (CredentialError, FlowError):
            return {"state": "attention", "message": "Authorization requires attention. Check protected storage or connect GitHub again.", "checked_at": None}

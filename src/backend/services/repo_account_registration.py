"""Coordinate verified owner registration and protected credential recovery.

Account metadata, binding persistence and the vault are separate capabilities;
there is deliberately no distributed transaction or hidden infrastructure lookup.
"""

import time
from uuid import uuid4

from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.domain.github.authorization import AuthorizationBinding
from src.backend.services.contracts.authorization_binding_repository import AuthorizationBindingRepository
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.contracts.credential_store import CredentialStore
from src.backend.services.models.registration import RegistrationResult
from src.backend.services.models.repo_account import RepoAccountCreate
from src.backend.services.repo_account_service import RepoAccountService


class RepoAccountRegistrationService:
    """Own explicit one-owner Save and binding-only reconnect with protected retention.

    Authorization supplies fresh evidence; RepoAccountService owns metadata and
    injected binding/store capabilities own retention. Vault readback precedes
    reported success, while uncertain commits are reconciled conservatively.
    Current access verification/refresh belongs to AccountAuthorizationService;
    device attempts and persistent Save retain separate ownership.
    """

    def __init__(self, authorization: GithubAuthorizationService, credentials: CredentialStore, *, now=time.time):
        """Retain explicit attempt/store dependencies without starting work.

        Args:
            authorization: Injected device-attempt/evidence workflow.
            credentials: Explicit protected-retention capability, not obtained through another service.
            now: Unix-epoch seconds source for checks and token-expiry decisions.

        Construction opens no database, accesses no vault entry and starts no work.
        """
        self._authorization = authorization
        self._credentials = credentials
        self._now = now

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
        saved = self._authorization.saved_result(attempt_id, candidate_id)
        if saved is not None:
            return saved
        with self._authorization.selection(attempt_id, candidate_id) as evidence:
            key = str(uuid4())
            store = self._credentials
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
                        self._authorization.uncertain(attempt_id)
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
                self._authorization.complete(attempt_id, candidate_id, result)
                return result
            except Exception:
                if not keep_credential:
                    try:
                        store.delete(key)
                    except CredentialError:
                        raise FlowError("credential_cleanup") from None
                raise

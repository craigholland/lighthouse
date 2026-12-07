"""Coordinate public credential authority and bounded native-only key downloads."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from threading import Lock
from uuid import UUID, uuid4

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.administration import AdministrativeAudit, OwnerAuthority
from src.backend.domain.errors.registry import (
    CredentialDownloadUnavailableError, NodeUnavailableError,
    RegistryConflictError, RegistryNotFoundError,
)
from src.backend.domain.registry import AgentRuntime, RuntimeLifecycle
from src.backend.domain.runtime_credential import PossessionState, RuntimeCredential
from src.backend.services.contracts.administrative_audit import AdministrativeAuditRepository
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_credentials import RuntimeKeyGenerator, RuntimeProofReader
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.runtime_credentials import (
    CredentialDownload, CredentialIssue, CredentialRedemption, CredentialSummary,
)


def current_utc() -> datetime:
    """Supply application time; focused checks may inject a deterministic clock."""
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class _PendingDownload:
    """Private execution state, never a persistent entity or public representation."""

    runtime_uid: UUID
    credential_uid: UUID
    expires: datetime
    pem: bytes = field(repr=False)


class RuntimeCredentialDownloads:
    """Retain at most 16 private downloads for five minutes in one Backend process.

    Composition supplies one shared buffer to worker-local credential Services.
    It contains no database Session. A restart loses all handles, requiring
    explicit key replacement. This is not a pluggable credential-store subsystem.
    """

    def __init__(self) -> None:
        """Create bounded execution state and its ordinary in-process guard."""
        self._items: dict[str, _PendingDownload] = {}
        self._lock = Lock()

    def stash(self, runtime_uid: UUID, credential_uid: UUID, pem: bytes, now: datetime) -> tuple[str, datetime]:
        """Replace this Runtime's handle; fail visibly if other pending slots fill.

        A failure after issuance is not a recoverable private-key copy. The
        Owner must explicitly replace that credential; no automatic retry occurs.
        """
        with self._lock:
            self._items = {
                key: item for key, item in self._items.items()
                if item.expires > now and item.runtime_uid != runtime_uid
            }
            if len(self._items) >= 16:
                raise CredentialDownloadUnavailableError(error_messages.PENDING_NATIVE_DOWNLOADS_ARE_FULL_REPLACE_WHEN_A_SLOT_IS_FREE)
            handle, expires = token_urlsafe(32), now + timedelta(minutes=5)
            self._items[handle] = _PendingDownload(runtime_uid, credential_uid, expires, pem)
            return handle, expires

    def take(self, request: CredentialRedemption, now: datetime) -> bytes:
        """Consume a handle before transfer; interrupted redemption is not replayed."""
        with self._lock:
            item = self._items.pop(request.download_handle.get_secret_value(), None)
        if item is None or item.expires <= now or (item.runtime_uid, item.credential_uid) != (request.runtime_uid, request.credential_uid):
            raise CredentialDownloadUnavailableError(error_messages.NATIVE_DOWNLOAD_IS_UNAVAILABLE_REPLACE_THE_CREDENTIAL)
        return item.pem

    def discard(self, runtime_uid: UUID) -> None:
        """Release retained private bytes for a revoked Runtime credential."""
        with self._lock:
            self._items = {key: item for key, item in self._items.items() if item.runtime_uid != runtime_uid}


class RuntimeCredentialService:
    """Own issuance/replacement, save facts and native download coordination.

    Adapters establish Owner authority. Registry/audit ports share a worker-local
    Session; downloads are process-local execution state. Node owns proof and
    Sessions. Every Node operation rechecks current PostgreSQL credentials, so
    Backend revocation never depends on a successful Redis or Node RPC call.
    """

    def __init__(
        self, repository: RegistryRepository, transactions: TransactionManager,
        audit: AdministrativeAuditRepository, keys: RuntimeKeyGenerator,
        downloads: RuntimeCredentialDownloads, *, proof: RuntimeProofReader | None = None,
        clock: Callable[[], datetime] = current_utc,
    ) -> None:
        """Retain explicit per-worker ports and the separately composed buffer."""
        self._repository, self._transactions, self._audit = repository, transactions, audit
        self._keys, self._downloads, self._proof, self._clock = keys, downloads, proof, clock

    def _runtime(self, runtime_uid: UUID, *, lock: bool = False) -> AgentRuntime:
        """Read in an existing scope; retired Runtimes cannot receive new credentials."""
        runtime = self._repository.get_runtime(runtime_uid, for_update=lock)
        if runtime is None:
            raise RegistryNotFoundError(error_messages.RUNTIME_DOES_NOT_EXIST)
        return runtime

    def _credential(self, runtime: AgentRuntime) -> RuntimeCredential | None:
        """Require the current public credential to match its retained Runtime."""
        if runtime.credential_ref is None:
            return None
        credential = self._repository.get_credential(runtime.credential_ref)
        if credential is None or credential.runtime_uid != runtime.uid or credential.revoked_datetime is not None:
            raise RegistryConflictError(error_messages.CURRENT_CREDENTIAL_CANNOT_ESTABLISH_AUTHORITY)
        return credential

    def _summary(self, runtime: AgentRuntime, credential: RuntimeCredential | None, state: PossessionState) -> CredentialSummary:
        """Translate public facts only; download/save never upgrades proof state."""
        return CredentialSummary(
            runtime_uid=runtime.uid, credential_uid=None if credential is None else credential.uid,
            created_datetime=None if credential is None else credential.created_datetime,
            saved_datetime=None if credential is None else credential.saved_datetime, possession=state,
        )

    def issue(self, runtime_uid: UUID, *, owner: OwnerAuthority) -> CredentialIssue:
        """Generate outside transactions, then atomically replace public authority.

        Previous credentials are revoked and the same Runtime UID is retained.
        Unknown commit or lost download requires inspection/explicit replacement,
        never a silent second issuance. No private key enters audit or persistence.
        """
        with self._transactions.transaction(read_only=True):
            if self._runtime(runtime_uid).lifecycle is RuntimeLifecycle.RETIRED:
                raise RegistryConflictError(error_messages.RETIRED_RUNTIME_CANNOT_RECEIVE_CREDENTIALS)
        generated = self._keys.generate()
        now = self._clock()
        credential = RuntimeCredential(uuid4(), runtime_uid, generated.public_key, now)
        with self._transactions.transaction():
            runtime = self._runtime(runtime_uid, lock=True)
            if runtime.lifecycle is RuntimeLifecycle.RETIRED:
                raise RegistryConflictError(error_messages.RETIRED_RUNTIME_CANNOT_RECEIVE_CREDENTIALS)
            previous = self._credential(runtime)
            if previous is not None:
                self._repository.save_credential(replace(previous, revoked_datetime=now))
            self._repository.add_credential(credential)
            runtime = replace(runtime, credential_ref=credential.uid)
            self._repository.save_runtime(runtime)
            self._audit.append(AdministrativeAudit(
                uuid4(), "runtime.credential.replace" if previous else "runtime.credential.issue",
                owner.actor, runtime_uid, now,
            ))
        handle, expires = self._downloads.stash(runtime_uid, credential.uid, generated.private_key_pem, now)
        return CredentialIssue(
            summary=self._summary(runtime, credential, PossessionState.UNKNOWN),
            download_handle=handle, expires_datetime=expires,
        )

    def redeem(self, request: CredentialRedemption, *, owner: OwnerAuthority) -> CredentialDownload:
        """Consume once, verify current authority, then return bytes to native Rust.

        Rust saves with restrictive OS protection and returns only safe metadata
        to React. A failed/uncertain transfer requires explicit replacement.
        """
        pem = self._downloads.take(request, self._clock())
        with self._transactions.transaction(read_only=True):
            runtime = self._runtime(request.runtime_uid)
            credential = self._credential(runtime)
            if runtime.lifecycle is RuntimeLifecycle.RETIRED or credential is None or credential.uid != request.credential_uid:
                raise CredentialDownloadUnavailableError(error_messages.CREDENTIAL_IS_NO_LONGER_CURRENT)
        return CredentialDownload(
            runtime_uid=runtime.uid, credential_uid=credential.uid,
            filename=f"{runtime.uid}.pem", private_key_pem=pem,
        )

    def confirm_saved(self, runtime_uid: UUID, credential_uid: UUID, *, owner: OwnerAuthority) -> CredentialSummary:
        """Record native save confirmation only; this does not prove possession."""
        with self._transactions.transaction():
            runtime = self._runtime(runtime_uid, lock=True)
            credential = self._credential(runtime)
            if credential is None or credential.uid != credential_uid:
                raise RegistryConflictError(error_messages.SAVED_CREDENTIAL_IS_NO_LONGER_CURRENT)
            if credential.saved_datetime is None:
                credential = replace(credential, saved_datetime=self._clock())
                self._repository.save_credential(credential)
                self._audit.append(AdministrativeAudit(
                    uuid4(), "runtime.credential.save_confirmed", owner.actor, runtime_uid, credential.saved_datetime,
                ))
        return self._summary(runtime, credential, PossessionState.UNKNOWN)

    def revoke(self, runtime_uid: UUID, *, owner: OwnerAuthority) -> CredentialSummary:
        """Revoke in PostgreSQL without requiring Node availability; retain identity."""
        with self._transactions.transaction():
            runtime = self._runtime(runtime_uid, lock=True)
            credential = self._credential(runtime)
            if credential is not None:
                now = self._clock()
                self._repository.save_credential(replace(credential, revoked_datetime=now))
                runtime = replace(runtime, credential_ref=None)
                self._repository.save_runtime(runtime)
                self._audit.append(AdministrativeAudit(uuid4(), "runtime.credential.revoke", owner.actor, runtime_uid, now))
        self._downloads.discard(runtime_uid)
        return self._summary(runtime, None, PossessionState.UNKNOWN)

    def summary(self, runtime_uid: UUID) -> CredentialSummary:
        """Read Node evidence outside SQL scopes and revalidate current credentials."""
        with self._transactions.transaction(read_only=True):
            runtime = self._runtime(runtime_uid)
            credential = self._credential(runtime)
        state = PossessionState.UNKNOWN
        if credential is not None and self._proof is not None:
            try:
                evidence = self._proof.get_possession(runtime_uid, credential.uid)
                state = PossessionState.AWAITING_PROOF if evidence is None else PossessionState.PROVEN
                if evidence is not None and (evidence.runtime_uid, evidence.credential_uid) != (runtime_uid, credential.uid):
                    raise NodeUnavailableError(error_messages.NODE_RETURNED_MISMATCHED_EVIDENCE)
            except NodeUnavailableError:
                state = PossessionState.UNKNOWN
            with self._transactions.transaction(read_only=True):
                if self._runtime(runtime_uid).credential_ref != credential.uid:
                    raise RegistryConflictError(error_messages.CREDENTIAL_CHANGED_REFRESH_THE_SUMMARY)
        return self._summary(runtime, credential, state)

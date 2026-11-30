"""Own process-local device attempts and verified selection state, not HTTP or storage.

Provider calls are request-driven. One-shot expiry timers clear retained state;
cancellation does not interrupt a provider call already executing elsewhere.
"""

import secrets
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from src.backend.domain.errors.github import FlowError, ProviderError
from src.backend.domain.github.authorization import DeviceGrant, GithubTokens, VerifiedSelection
from src.backend.domain.github.identity import GithubApp, GithubOwner, GithubUser
from src.backend.services.contracts.credential_store import CredentialStore
from src.backend.services.contracts.github_provider import GithubProvider


@dataclass(slots=True)
class _Attempt:
    """Private mutable state for one finite authorization workflow.

    Deadlines and next-poll times use the service's injected monotonic clock;
    intervals are seconds. Candidate keys identify one observed generation.
    Busy prevents overlapping operations, while committing defers local expiry
    and cancellation after persistence admission. Grant/token repr is redacted.
    A completed result is an in-memory acknowledgement-recovery value, not a ledger.
    """

    id: str
    app: GithubApp
    grant: DeviceGrant | None = field(repr=False)
    user_code: str
    deadline: float
    interval: int
    next_poll: float
    status: str = "pending"
    message: str = "Complete authorization on GitHub."
    tokens: GithubTokens | None = field(default=None, repr=False)
    user: GithubUser | None = None
    candidates: dict[str, GithubOwner] = field(default_factory=dict)
    busy: bool = False
    committing: bool = False
    saved_candidate: str | None = None
    result: object | None = None
    timer: object | None = field(default=None, repr=False)


class GithubAuthorizationService:
    """Own device-flow state, expiry, polling admission and verified candidate use.

    Injected provider/store capabilities isolate infrastructure. A reentrant lock
    protects process-local attempts; external I/O runs outside it. Busy/committing
    flags serialize each attempt's state transitions, not all provider/store work.
    At most 16 retained attempts are admitted. Restart loses attempts/results;
    multiple application processes do not share this state.
    """

    def __init__(self, provider: GithubProvider | None, credentials: CredentialStore, *, now: Callable[[], float] = time.monotonic, timer_factory=threading.Timer):
        """Retain capabilities and initialize empty state without starting I/O or timers.

        Args:
            provider: Configured capability, or None to leave authorization unavailable.
            credentials: Caller-owned protected-store capability used for readiness.
            now: Consistent monotonic-seconds source for workflow timing.
            timer_factory: One-shot timer factory; tests can supply deterministic timers.
        """
        self._provider = provider
        self._credentials = credentials
        self._now = now
        self._attempts: dict[str, _Attempt] = {}
        self._lock = threading.RLock()
        self._timer_factory = timer_factory

    @property
    def configured(self) -> bool:
        """Whether a provider capability was supplied, without testing its live configuration."""
        return self._provider is not None

    @property
    def protected_storage_available(self) -> bool:
        """Whether the injected store is available, without accessing an entry."""
        return self._credentials.available

    def start(self) -> dict:
        """Verify App configuration, request a grant and retain one finite attempt.

        Returns:
            Public verification instructions and an unpredictable attempt identifier.

        Raises:
            FlowError: Configuration/storage readiness or the retained-attempt cap fails.
            ProviderError: App verification or device grant issuance fails.

        A daemon one-shot timer schedules expiry at a capped 900-second grant
        lifetime. It skips an admitted persistence commit; this is not a hard
        deadline for clearing state or stopping work.
        Concurrent starts perform provider I/O outside the lock and recheck capacity
        before retaining state. No network polling worker is started.
        """
        if not self.configured:
            raise FlowError("unconfigured")
        if not self._credentials.available:
            raise FlowError("credential_store")
        with self._lock:
            self._prune()
            if len(self._attempts) >= 16:
                raise FlowError("busy")
        app = self._provider.application()
        grant = self._provider.begin()
        now = self._now()
        attempt = _Attempt(secrets.token_urlsafe(32), app, grant, grant.user_code, now + min(900, grant.expires_in), grant.interval, now + grant.interval)
        with self._lock:
            self._prune()
            if len(self._attempts) >= 16:
                raise FlowError("busy")
            self._attempts[attempt.id] = attempt
            attempt.timer = self._timer_factory(min(900, grant.expires_in), self._expire, args=(attempt.id,))
            attempt.timer.daemon = True
            attempt.timer.start()
            return self._snapshot(attempt)

    def _expire(self, attempt_id: str) -> None:
        """Clear a timed-out attempt unless terminal or already admitted to persistence.

        This timer callback owns only local state cleanup; it does not stop network
        I/O. A committing attempt finishes through its selection context instead.
        """
        with self._lock:
            attempt = self._attempts.get(attempt_id)
            if attempt is not None and not attempt.committing and attempt.status not in ("completed", "cancelled", "denied", "failed"):
                self._clear(attempt, "expired", "Authorization attempt expired. Connect GitHub again.")

    def _prune(self) -> None:
        """Expire retained state and remove idle entries more than 60 seconds past deadline.

        The caller holds the service lock. Busy work is retained; completed results
        survive only this finite in-memory window, never process restart.
        """
        for key, attempt in list(self._attempts.items()):
            if self._now() >= attempt.deadline:
                if attempt.status not in ("completed", "cancelled", "denied", "failed") and not attempt.committing:
                    self._clear(attempt, "expired", "Authorization attempt expired. Connect GitHub again.")
                if self._now() > attempt.deadline + 60 and not attempt.busy:
                    del self._attempts[key]

    @staticmethod
    def _clear(attempt: _Attempt, status: str, message: str) -> None:
        """Set a terminal outcome, discard grant/tokens/candidates and cancel its timer.

        Callers hold the lock. Saved result metadata is intentionally retained for
        matching acknowledgement recovery. Provider grants are not remotely revoked.
        """
        attempt.status = status
        attempt.message = message
        attempt.grant = None
        attempt.tokens = None
        attempt.candidates.clear()
        if attempt.timer is not None:
            attempt.timer.cancel()
            attempt.timer = None

    def _get(self, attempt_id: str) -> _Attempt:
        """Prune and resolve an attempt while the caller holds the lock.

        Raises:
            FlowError: No retained attempt has that identifier.
        """
        self._prune()
        attempt = self._attempts.get(attempt_id)
        if attempt is None:
            raise FlowError("unknown_attempt")
        return attempt

    def _active(self, attempt: _Attempt) -> None:
        """Require pending/authorized state, applying expiry before persistence admission.

        Raises:
            FlowError: The attempt has expired, been cancelled or reached a terminal state.
        """
        if self._now() >= attempt.deadline and not attempt.committing:
            self._clear(attempt, "expired", "Authorization attempt expired. Connect GitHub again.")
        if attempt.status not in ("pending", "authorized"):
            raise FlowError("inactive_attempt")

    def _snapshot(self, attempt: _Attempt) -> dict:
        """Build public status without exposing device credentials or access/refresh tokens.

        Remaining lifetime and retry hints are relative seconds. can_save is a state
        readiness hint, not proof that database or a future protected write will succeed.
        The caller holds the lock; this function performs no provider/storage I/O.
        """
        return {
            "attempt_id": attempt.id, "status": attempt.status, "message": attempt.message,
            "user_code": attempt.user_code if attempt.status == "pending" else None,
            "verification_uri": "https://github.com/login/device" if attempt.status == "pending" else None,
            "expires_in": max(0, int(attempt.deadline - self._now())),
            "next_poll_in": max(1, int(attempt.next_poll - self._now() + 0.999)),
            "can_save": attempt.status == "authorized" and not attempt.busy and self._credentials.available,
            "authorized_user": None if attempt.user is None else {"id": str(attempt.user.id), "login": attempt.user.login},
            "installation_url": f"https://github.com/apps/{attempt.app.slug}/installations/new",
        }

    def status(self, attempt_id: str) -> dict:
        """Read a retained public snapshot, pruning local expired state under the lock.

        Unknown/removed identifiers raise FlowError. Reading status starts no provider
        polling and does not restore an attempt after API restart.
        """
        with self._lock:
            return self._snapshot(self._get(attempt_id))

    def cancel(self, attempt_id: str) -> dict:
        """Discard temporary state unless Save has crossed into persistence.

        Returns:
            A cancelled snapshot, or the existing completed result status.

        Raises:
            FlowError: The attempt is unknown or persistence is already committing.

        Cancellation is locally repeatable while retained. It neither revokes tokens
        at GitHub nor interrupts an in-flight provider call; late evidence is rejected.
        """
        with self._lock:
            attempt = self._get(attempt_id)
            if attempt.committing:
                raise FlowError("busy")
            if attempt.status != "completed":
                self._clear(attempt, "cancelled", "Authorization cancelled; temporary credentials discarded.")
            return self._snapshot(attempt)

    def poll(self, attempt_id: str) -> dict:
        """Perform at most one interval-admitted exchange and evidence-verification step.

        Returns:
            Public pending, authorized or terminal state; early/busy polls do no I/O.

        Raises:
            FlowError: The attempt is unknown/pruned, or cancellation/expiry is
                detected while accepting an in-flight provider result.

        Pending/slow-down/outage classifications advance retry timing. After exchange,
        retained tokens allow transient verification recovery without reusing a
        consumed device code. User/installations are checked outside the lock, then
        active state is rechecked so cancelled/expired late results are not accepted.
        Provider socket timeouts are not a hard total shutdown deadline. No permanent network polling loop exists.
        """
        with self._lock:
            attempt = self._get(attempt_id)
            if attempt.status != "pending" or attempt.busy or self._now() < attempt.next_poll:
                return self._snapshot(attempt)
            attempt.busy = True
            attempt.next_poll = self._now() + attempt.interval
        try:
            if attempt.tokens is None:
                grant = attempt.grant
                if grant is None:
                    raise FlowError("inactive_attempt")
                tokens = self._provider.exchange(grant.device_code)
                with self._lock:
                    self._active(attempt)
                    attempt.tokens = tokens
                    attempt.grant = None
            with self._lock:
                self._active(attempt)
                tokens = attempt.tokens
            user = self._provider.user(tokens.access_token)
            with self._lock:
                self._active(attempt)
            owners = self._provider.owners(tokens.access_token, attempt.app.id)
            with self._lock:
                self._active(attempt)
                attempt.user = user
                attempt.candidates = {secrets.token_urlsafe(24): owner for owner in owners}
                attempt.status = "authorized"
                attempt.message = "Authorization completed. Select one repository owner to register."
        except ProviderError as error:
            with self._lock:
                if attempt.status == "pending" and self._now() < attempt.deadline:
                    if error.kind == "slow_down":
                        attempt.interval = max(attempt.interval + 5, error.retry_after)
                    if error.kind in ("pending", "slow_down", "unavailable", "rate_limited"):
                        attempt.next_poll = self._now() + max(attempt.interval, error.retry_after, 10 if error.kind == "unavailable" else 0)
                        attempt.message = "Waiting for GitHub authorization." if error.kind in ("pending", "slow_down") else "GitHub is unavailable or rate limited. Waiting before retry."
                    else:
                        self._clear(attempt, "denied" if error.kind == "denied" else "expired" if error.kind == "expired" else "failed", "GitHub authorization failed or was denied. Connect GitHub again.")
        finally:
            with self._lock:
                attempt.busy = False
        return self.status(attempt_id)

    def candidates(self, attempt_id: str, *, refresh: bool = False) -> tuple[tuple[str, GithubOwner], ...]:
        """Return the current generation or explicitly refresh verified installation owners.

        Args:
            attempt_id: Retained authorized attempt identifier.
            refresh: Invalidate existing candidate keys before fresh provider checks.

        Returns:
            Opaque-key/owner pairs; a successful empty discovery is an empty tuple.

        Raises:
            FlowError: State is inactive/busy, or the authorizing identity changed.
            ProviderError: Refresh evidence could not be obtained.

        A failed refresh leaves the old generation invalid. Cancellation during I/O
        prevents late results from becoming current candidates.
        """
        with self._lock:
            attempt = self._get(attempt_id)
            self._active(attempt)
            if attempt.status != "authorized" or attempt.busy:
                raise FlowError("not_authorized")
            if not refresh:
                return tuple(attempt.candidates.items())
            attempt.busy = True
            attempt.candidates.clear()
            tokens = attempt.tokens
        try:
            user = self._provider.user(tokens.access_token)
            with self._lock:
                self._active(attempt)
            owners = self._provider.owners(tokens.access_token, attempt.app.id)
            with self._lock:
                self._active(attempt)
                if user.id != attempt.user.id:
                    raise FlowError("identity_changed")
                attempt.candidates = {secrets.token_urlsafe(24): owner for owner in owners}
                return tuple(attempt.candidates.items())
        finally:
            with self._lock:
                attempt.busy = False

    def saved_result(self, attempt_id: str, candidate_id: str):
        """Return a completed result only for its original candidate while still retained.

        Returns:
            The prior registration output, or None for a not-yet-completed attempt.

        Raises:
            FlowError: The attempt is gone or a different candidate requests replay.

        This acknowledges the same operation; it cannot register another owner or
        recover process-lost state.
        """
        with self._lock:
            attempt = self._get(attempt_id)
            if attempt.status == "completed":
                if attempt.saved_candidate != candidate_id:
                    raise FlowError("invalid_candidate")
                return attempt.result
            return None

    @contextmanager
    def selection(self, attempt_id: str, candidate_id: str) -> Iterator[VerifiedSelection]:
        """Reverify one selected owner and admit its persistence operation exclusively.

        Args:
            attempt_id: Retained authorized attempt.
            candidate_id: Opaque key from its current verified generation.

        Yields:
            Fresh user/owner observations with the App identity verified at start
            and the token pair retained from exchange, for one registration.

        Raises:
            FlowError: State/candidate/identity/access changed before admission.
            ProviderError: Fresh provider evidence could not be obtained.

        Busy guards overlapping attempt work. After revalidation, committing prevents
        Cancel/expiry from promising rollback of vault/database writes. The lock is not
        held over caller persistence; finally releases admission and prunes state.
        """
        with self._lock:
            attempt = self._get(attempt_id)
            self._active(attempt)
            owner = attempt.candidates.get(candidate_id)
            if attempt.status != "authorized" or attempt.busy or owner is None:
                raise FlowError("invalid_candidate")
            attempt.busy = True
            tokens = attempt.tokens
        try:
            user = self._provider.user(tokens.access_token)
            with self._lock:
                self._active(attempt)
            owners = self._provider.owners(tokens.access_token, attempt.app.id)
            current = next((row for row in owners if row.installation_id == owner.installation_id and row.github_id == owner.github_id and row.account_type == owner.account_type), None)
            with self._lock:
                self._active(attempt)
                if user.id != attempt.user.id or current is None:
                    attempt.candidates.clear()
                    raise FlowError("identity_changed")
                # This explicit Save has crossed into persistence. Cancellation
                # cannot promise to undo a vault/database commit already underway.
                attempt.committing = True
            yield VerifiedSelection(attempt.app, user, current, tokens)
        finally:
            with self._lock:
                attempt.committing = False
                attempt.busy = False
                self._prune()

    def complete(self, attempt_id: str, candidate_id: str, result: object) -> None:
        """Retain matching replay output and clear sensitive state after confirmed Save.

        The registration caller supplies the original candidate/result while owning
        selection admission. The result remains process-local and finite-lived.
        """
        with self._lock:
            attempt = self._get(attempt_id)
            attempt.saved_candidate = candidate_id
            attempt.result = result
            self._clear(attempt, "completed", "Selected Repo Account saved.")

    def uncertain(self, attempt_id: str) -> None:
        """Freeze an unknown registration outcome and clear reusable temporary secrets.

        Registration retains a potentially committed protected entry separately.
        This failed attempt cannot bind the same token pair to another owner; recovery
        requires checking stored state or beginning a new authorization.
        """
        with self._lock:
            self._clear(self._get(attempt_id), "failed", "Registration outcome requires attention. Check the stored account or reconnect; this attempt cannot save another account.")

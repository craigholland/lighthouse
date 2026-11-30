"""Short-lived device attempts. Polling runs only on explicit bounded requests."""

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
    def __init__(self, provider: GithubProvider | None, credentials: CredentialStore, *, now: Callable[[], float] = time.monotonic, timer_factory=threading.Timer):
        self.provider = provider
        self.credentials = credentials
        self._now = now
        self._attempts: dict[str, _Attempt] = {}
        self._lock = threading.RLock()
        self._timer_factory = timer_factory

    @property
    def configured(self) -> bool:
        return self.provider is not None

    def start(self) -> dict:
        if not self.configured:
            raise FlowError("unconfigured")
        if not self.credentials.available:
            raise FlowError("credential_store")
        with self._lock:
            self._prune()
            if len(self._attempts) >= 16:
                raise FlowError("busy")
        app = self.provider.application()
        grant = self.provider.begin()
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
        with self._lock:
            attempt = self._attempts.get(attempt_id)
            if attempt is not None and not attempt.committing and attempt.status not in ("completed", "cancelled", "denied", "failed"):
                self._clear(attempt, "expired", "Authorization attempt expired. Connect GitHub again.")

    def _prune(self) -> None:
        for key, attempt in list(self._attempts.items()):
            if self._now() >= attempt.deadline:
                if attempt.status not in ("completed", "cancelled", "denied", "failed") and not attempt.committing:
                    self._clear(attempt, "expired", "Authorization attempt expired. Connect GitHub again.")
                if self._now() > attempt.deadline + 60 and not attempt.busy:
                    del self._attempts[key]

    @staticmethod
    def _clear(attempt: _Attempt, status: str, message: str) -> None:
        attempt.status = status
        attempt.message = message
        attempt.grant = None
        attempt.tokens = None
        attempt.candidates.clear()
        if attempt.timer is not None:
            attempt.timer.cancel()
            attempt.timer = None

    def _get(self, attempt_id: str) -> _Attempt:
        self._prune()
        attempt = self._attempts.get(attempt_id)
        if attempt is None:
            raise FlowError("unknown_attempt")
        return attempt

    def _active(self, attempt: _Attempt) -> None:
        if self._now() >= attempt.deadline and not attempt.committing:
            self._clear(attempt, "expired", "Authorization attempt expired. Connect GitHub again.")
        if attempt.status not in ("pending", "authorized"):
            raise FlowError("inactive_attempt")

    def _snapshot(self, attempt: _Attempt) -> dict:
        return {
            "attempt_id": attempt.id, "status": attempt.status, "message": attempt.message,
            "user_code": attempt.user_code if attempt.status == "pending" else None,
            "verification_uri": "https://github.com/login/device" if attempt.status == "pending" else None,
            "expires_in": max(0, int(attempt.deadline - self._now())),
            "next_poll_in": max(1, int(attempt.next_poll - self._now() + 0.999)),
            "can_save": attempt.status == "authorized" and not attempt.busy and self.credentials.available,
            "authorized_user": None if attempt.user is None else {"id": str(attempt.user.id), "login": attempt.user.login},
            "installation_url": f"https://github.com/apps/{attempt.app.slug}/installations/new",
        }

    def status(self, attempt_id: str) -> dict:
        with self._lock:
            return self._snapshot(self._get(attempt_id))

    def cancel(self, attempt_id: str) -> dict:
        with self._lock:
            attempt = self._get(attempt_id)
            if attempt.committing:
                raise FlowError("busy")
            if attempt.status != "completed":
                self._clear(attempt, "cancelled", "Authorization cancelled; temporary credentials discarded.")
            return self._snapshot(attempt)

    def poll(self, attempt_id: str) -> dict:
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
                tokens = self.provider.exchange(grant.device_code)
                with self._lock:
                    self._active(attempt)
                    attempt.tokens = tokens
                    attempt.grant = None
            with self._lock:
                self._active(attempt)
                tokens = attempt.tokens
            user = self.provider.user(tokens.access_token)
            with self._lock:
                self._active(attempt)
            owners = self.provider.owners(tokens.access_token, attempt.app.id)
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
            user = self.provider.user(tokens.access_token)
            with self._lock:
                self._active(attempt)
            owners = self.provider.owners(tokens.access_token, attempt.app.id)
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
        with self._lock:
            attempt = self._get(attempt_id)
            if attempt.status == "completed":
                if attempt.saved_candidate != candidate_id:
                    raise FlowError("invalid_candidate")
                return attempt.result
            return None

    @contextmanager
    def selection(self, attempt_id: str, candidate_id: str) -> Iterator[VerifiedSelection]:
        with self._lock:
            attempt = self._get(attempt_id)
            self._active(attempt)
            owner = attempt.candidates.get(candidate_id)
            if attempt.status != "authorized" or attempt.busy or owner is None:
                raise FlowError("invalid_candidate")
            attempt.busy = True
            tokens = attempt.tokens
        try:
            user = self.provider.user(tokens.access_token)
            with self._lock:
                self._active(attempt)
            owners = self.provider.owners(tokens.access_token, attempt.app.id)
            current = next((row for row in owners if row.installation_id == owner.installation_id and row.github_id == owner.github_id and row.account_type == owner.account_type), None)
            with self._lock:
                self._active(attempt)
                if user.id != attempt.user.id or current is None:
                    attempt.candidates.clear()
                    raise FlowError("identity_changed")
                # This explicit Save has crossed into persistence. Cancellation
                # cannot promise to undo a vault/SQLite commit already underway.
                attempt.committing = True
            yield VerifiedSelection(attempt.app, user, current, tokens)
        finally:
            with self._lock:
                attempt.committing = False
                attempt.busy = False
                self._prune()

    def complete(self, attempt_id: str, candidate_id: str, result: object) -> None:
        with self._lock:
            attempt = self._get(attempt_id)
            attempt.saved_candidate = candidate_id
            attempt.result = result
            self._clear(attempt, "completed", "Selected Repo Account saved.")

    def uncertain(self, attempt_id: str) -> None:
        with self._lock:
            self._clear(self._get(attempt_id), "failed", "Registration outcome requires attention. Check the stored account or reconnect; this attempt cannot save another account.")

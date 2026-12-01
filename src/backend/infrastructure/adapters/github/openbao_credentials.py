"""Retain only GitHub token pairs through a restricted OpenBao KV-v2 AppRole."""

from dataclasses import dataclass, field
import math
from pathlib import Path
import threading
import time
from uuid import UUID

from src.backend.domain.errors.github import CredentialError
from src.backend.domain.github.authorization import GithubTokens
from src.backend.infrastructure.adapters.github._openbao_http import _OpenBaoHttp
from src.backend.infrastructure.configuration import OpenBaoSettings


@dataclass(frozen=True, slots=True)
class _Lease:
    """Keep one renewable restricted token exclusively in process memory."""

    token: str = field(repr=False)
    expires: float
    renew_at: float


class OpenBaoCredentialStore:
    """Implement the existing GitHub CredentialStore without a generic secret API.

    Construction performs no I/O. Availability is a cheap cached hint refreshed
    explicitly by the admitted outer request before database scopes are opened.
    Every actual operation authenticates and validates its own bounded response.
    """

    def __init__(self, settings: OpenBaoSettings):
        """Keep private file locations and independent short state/authentication locks."""
        self._settings = settings
        self._state_lock, self._auth_lock = threading.Lock(), threading.Lock()
        self._probe_lock = threading.Lock()
        self._lease = None
        self._ready_until = self._probe_after = 0.0
        try:
            self._http = _OpenBaoHttp(settings.address, settings.ca_certificate_file)
            if not settings.role_id_file or not settings.secret_id_file or not settings.ca_certificate_file:
                raise ValueError
        except (ValueError, TypeError):
            self._http = None

    @property
    def available(self) -> bool:
        """Return a cached authenticated readiness hint, never contacting the vault."""
        now = time.monotonic()
        with self._state_lock:
            return bool(self._lease and now < min(self._ready_until, self._lease.expires))

    def refresh_availability(self) -> None:
        """Probe health/authentication at most once per short cache window.

        This does not establish GitHub authorization, read an entry or reject local
        metadata/replay operations. Failed probes are represented only as unavailable.
        """
        if not self._probe_lock.acquire(blocking=False):
            return
        try:
            with self._state_lock:
                if time.monotonic() < self._probe_after:
                    return
            deadline = time.monotonic() + 3.0
            if self._http is None:
                raise CredentialError("Protected credential configuration is unavailable")
            reply = self._http.request("GET", "sys/health", deadline=deadline)
            if (reply.status != 200 or not isinstance(reply.value, dict)
                    or reply.value.get("initialized") is not True or reply.value.get("sealed") is not False):
                raise CredentialError("Protected credential service is unavailable")
            self._authenticate(deadline)
            with self._state_lock:
                self._ready_until = self._probe_after = time.monotonic() + 5.0
        except CredentialError:
            with self._state_lock:
                self._ready_until = 0.0
                self._probe_after = time.monotonic() + 2.0
        finally:
            self._probe_lock.release()

    def put(self, key: str, tokens: GithubTokens) -> None:
        """Write once to the selected KV-v2 entry; caller must verify readback."""
        reference = _reference(key)
        value = _tokens({"access_token": tokens.access_token, "refresh_token": tokens.refresh_token,
                         "expires_at": tokens.expires_at, "refresh_expires_at": tokens.refresh_expires_at})
        reply = self._exchange("POST", "lighthouse/data/github/" + reference, {
            "data": {"access_token": value.access_token, "refresh_token": value.refresh_token,
                     "expires_at": value.expires_at, "refresh_expires_at": value.refresh_expires_at}})
        payload = reply.value.get("data") if isinstance(reply.value, dict) else None
        if (reply.status != 200 or not isinstance(payload, dict)
                or type(payload.get("version")) is not int or payload["version"] < 1
                or not isinstance(payload.get("created_time"), str)):
            raise CredentialError("Protected credential write could not be confirmed")

    def get(self, key: str) -> GithubTokens | None:
        """Read the exact reference; only the verified KV-v2 absent shape means None."""
        reply = self._exchange("GET", "lighthouse/data/github/" + _reference(key))
        if reply.status == 404 and reply.value == {"errors": []}:
            return None
        if reply.status != 200 or not isinstance(reply.value, dict):
            raise CredentialError("Protected credential read failed")
        payload = reply.value.get("data")
        if not isinstance(payload, dict) or not isinstance(payload.get("metadata"), dict):
            raise CredentialError("Protected credential value is invalid")
        metadata = payload["metadata"]
        if metadata.get("destroyed") is not False or metadata.get("deletion_time") != "":
            raise CredentialError("Protected credential value is invalid")
        return _tokens(payload.get("data"))

    def delete(self, key: str) -> None:
        """Permanently remove the exact entry and all versions; missing is idempotent."""
        reply = self._exchange("DELETE", "lighthouse/metadata/github/" + _reference(key))
        if reply.status != 204 or reply.value is not None:
            raise CredentialError("Protected credential deletion could not be confirmed")

    def _exchange(self, method, path, data=None):
        """Authenticate before one KV request; never replay a failed mutation."""
        deadline = time.monotonic() + 3.0
        lease = self._authenticate(deadline)
        try:
            reply = self._http.request(method, path, deadline=deadline, token=lease.token, data=data)
            if reply.status in (400, 401, 403, 429, 500, 502, 503):
                raise CredentialError("Protected credential operation is unavailable")
            return reply
        except CredentialError:
            with self._state_lock:
                # A late failure using an old token must not erase a newer login.
                if self._lease is lease:
                    self._lease = None
                    self._ready_until = 0.0
            raise

    def _authenticate(self, deadline):
        """Serialize bounded renewal/login without holding the availability state lock."""
        if self._http is None:
            raise CredentialError("Protected credential configuration is unavailable")
        with self._state_lock:
            lease = self._lease
        if lease and time.monotonic() < lease.renew_at:
            return lease
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not self._auth_lock.acquire(timeout=remaining):
            raise CredentialError("Protected credential authentication is busy")
        try:
            with self._state_lock:
                lease = self._lease
            if lease and time.monotonic() < lease.renew_at:
                return lease
            started = time.monotonic()
            if lease and started < lease.expires:
                try:
                    reply = self._http.request("POST", "auth/token/renew-self", deadline=deadline, token=lease.token, data={})
                    renewed = _lease(reply, started)
                except CredentialError:
                    renewed = None
                if renewed is not None:
                    with self._state_lock:
                        self._lease = renewed
                    return renewed
            started = time.monotonic()
            reply = self._http.request("POST", "auth/approle/login", deadline=deadline, data={
                "role_id": _private_file(self._settings.role_id_file),
                "secret_id": _private_file(self._settings.secret_id_file)})
            fresh = _lease(reply, started)
            with self._state_lock:
                self._lease = fresh
            return fresh
        except CredentialError:
            with self._state_lock:
                self._lease = None
                self._ready_until = 0.0
            raise
        finally:
            self._auth_lock.release()


def _private_file(location):
    """Read a bounded operator-managed identity file without disclosing its contents."""
    try:
        path = Path(location)
        if not path.is_file():
            raise ValueError
        with path.open("rb") as stream:
            raw = stream.read(4099)
        value = raw.decode("utf-8").rstrip("\r\n")
        if len(raw) > 4098 or not value or len(value) > 4096 or any(c in value for c in "\x00\r\n"):
            raise ValueError
        return value
    except (ValueError, OSError, UnicodeError, TypeError):
        raise CredentialError("Protected credential identity is unavailable") from None


def _reference(key):
    """Accept only a canonical caller-generated UUID, never an arbitrary vault path."""
    try:
        if not isinstance(key, str) or str(UUID(key)) != key:
            raise ValueError
        return key
    except (ValueError, TypeError, AttributeError):
        raise CredentialError("Protected credential reference is invalid") from None


def _tokens(value):
    """Validate the exact native pair schema while preserving numeric expiry values."""
    if not isinstance(value, dict) or set(value) != {"access_token", "refresh_token", "expires_at", "refresh_expires_at"}:
        raise CredentialError("Protected credential value is invalid")
    if any(not isinstance(value[key], str) or not value[key] for key in ("access_token", "refresh_token")):
        raise CredentialError("Protected credential value is invalid")
    for key in ("expires_at", "refresh_expires_at"):
        expiry = value[key]
        try:
            valid = type(expiry) in (int, float) and expiry > 0 and math.isfinite(expiry)
        except OverflowError:
            valid = False
        if not valid:
            raise CredentialError("Protected credential value is invalid")
    return GithubTokens(**value)


def _lease(reply, started):
    """Accept only a short renewable application token, never a root/default token."""
    auth = reply.value.get("auth") if isinstance(reply.value, dict) else None
    if (reply.status != 200 or not isinstance(auth, dict)
            or not isinstance(auth.get("client_token"), str) or not auth["client_token"]
            or auth.get("policies") != ["lighthouse-github"] or auth.get("renewable") is not True
            or type(auth.get("lease_duration")) is not int or not 0 < auth["lease_duration"] <= 3600
            or any(c in auth["client_token"] for c in "\r\n\x00")
            or time.monotonic() >= started + auth["lease_duration"]):
        raise CredentialError("Protected credential authentication failed")
    duration = auth["lease_duration"]
    return _Lease(auth["client_token"], started + duration, started + duration * 0.7)

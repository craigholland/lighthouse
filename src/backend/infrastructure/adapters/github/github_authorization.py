"""Translate fixed-host GitHub device/user/installation HTTP into application values.

This adapter owns HTTPS payload parsing and classified failures, not attempt
state, owner registration or secret persistence. Redirects are never followed.
"""

import json
import re
import time
import math
import threading
from http.client import HTTPException
from collections.abc import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import HTTPRedirectHandler, Request, build_opener

from src.backend.domain.github.authorization import DeviceGrant, GithubTokens
from src.backend.domain.github.identity import GithubApp, GithubOwner, GithubUser
from src.backend.domain.errors.github import ProviderError


class _NoRedirect(HTTPRedirectHandler):
    """Private urllib redirect policy preventing credential-bearing request forwarding."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Refuse redirect construction so urllib reports the response instead of following it."""
        return None


class GithubAuthorization:
    """Implement GithubProvider with public-client device authorization.

    Only github.com/api.github.com HTTPS is used. The adapter verifies App metadata,
    reads the actual user and paginates accessible installation owners. It uses no
    App secret/private key and does not mutate repositories or install Apps.
    Socket timeouts, response/page caps and between-page elapsed checks are soft
    operational bounds, not interruptible end-to-end deadlines.
    """

    def __init__(self, client_id: str, slug: str, *, opener=None, now: Callable[[], float] = time.time, monotonic: Callable[[], float] = time.monotonic):
        """Validate public configuration and retain transport/clock dependencies without I/O.

        Args:
            client_id: Public App client identifier, not a credential secret.
            slug: Public App slug used for metadata verification and installation links.
            opener: Optional urllib-compatible transport; defaults to no redirects.
            now: Unix-epoch seconds source for token expiries/rate-reset interpretation.
            monotonic: Clock for local backoff and between-page elapsed checks.

        Raises:
            ValueError: Public configuration syntax is invalid.

        A lock protects shared adapter backoff state, not an entire network call.
        """
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", client_id) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            raise ValueError("Invalid public GitHub App configuration")
        self.client_id = client_id
        self.slug = slug
        self._opener = opener or build_opener(_NoRedirect())
        self._now = now
        self._monotonic = monotonic
        self._rate_lock = threading.Lock()
        self._blocked_until = 0.0

    def _request(self, url: str, *, form: dict | None = None, token: str | None = None, timeout: float = 10) -> tuple[dict, str]:
        """Perform one fixed-host JSON request and classify transport/provider failures.

        Args:
            url: HTTPS URL restricted to the two permitted GitHub hosts.
            form: Optional form body; absence selects a GET request.
            token: Optional backend credential placed only in the Authorization header.
            timeout: Socket timeout passed to the opener, not a total elapsed deadline.

        Returns:
            Parsed object payload and pagination Link header.

        Raises:
            ProviderError: Invalid payload/URL, revocation, denial, rate limit or outage.

        Reads at most one MiB plus an overflow sentinel and closes responses/errors.
        HTTP rate hints update shared monotonic backoff; blocked calls fail without
        sleeping. Blocking open/read is not forcibly interrupted by service Cancel.
        """
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc not in ("github.com", "api.github.com") or parsed.username or parsed.fragment:
            raise ProviderError("invalid_response")
        headers = {"Accept": "application/json", "User-Agent": "Lighthouse", "X-GitHub-Api-Version": "2026-03-10"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        data = None if form is None else urlencode(form).encode("ascii")
        if data is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        request = Request(url, data=data, headers=headers)
        with self._rate_lock:
            if self._monotonic() < self._blocked_until:
                raise ProviderError("rate_limited", math.ceil(self._blocked_until - self._monotonic()))
        try:
            with self._opener.open(request, timeout=max(0.1, timeout)) as response:
                raw = response.read(1_048_577)
                if len(raw) > 1_048_576:
                    raise ProviderError("invalid_response")
                body = json.loads(raw)
                if not isinstance(body, dict):
                    raise ProviderError("invalid_response")
                return body, response.headers.get("Link", "")
        except HTTPError as error:
            try:
                if error.code == 401:
                    raise ProviderError("revoked") from None
                if error.code in (403, 429):
                    retry = error.headers.get("Retry-After", "")
                    if error.code == 429 or retry or error.headers.get("X-RateLimit-Remaining") == "0":
                        reset = error.headers.get("X-RateLimit-Reset", "")
                        delay = max(1, int(retry) if retry.isdecimal() and len(retry) <= 9 else 60, math.ceil(int(reset) - self._now()) if reset.isdecimal() and len(reset) <= 12 else 0)
                        with self._rate_lock:
                            self._blocked_until = max(self._blocked_until, self._monotonic() + delay)
                        raise ProviderError("rate_limited", delay) from None
                    raise ProviderError("denied") from None
                raise ProviderError("unavailable") from None
            finally:
                error.close()
        except (URLError, OSError, TimeoutError, HTTPException):
            raise ProviderError("unavailable") from None
        except (ValueError, TypeError, UnicodeError):
            raise ProviderError("invalid_response") from None

    def application(self) -> GithubApp:
        """Fetch public App metadata and require matching configured client ID and slug.

        Returns:
            Native verified App identity used by the authorization workflow.

        Raises:
            ProviderError: Identity/configuration mismatch or invalid provider response.
        """
        body, _ = self._request(f"https://api.github.com/apps/{self.slug}")
        if body.get("client_id") != self.client_id or body.get("slug") != self.slug:
            raise ProviderError("configuration")
        return GithubApp(_integer(body, "id"), self.client_id, self.slug)

    def begin(self) -> DeviceGrant:
        """Request an expiring device grant and require the official verification URI.

        The response separates the private exchange code from the human-facing code.
        No polling, browser opening, installation or account registration occurs here.
        """
        body, _ = self._request("https://github.com/login/device/code", form={"client_id": self.client_id, "scope": "offline_access"})
        self._oauth_error(body)
        if body.get("verification_uri") != "https://github.com/login/device":
            raise ProviderError("invalid_response")
        return DeviceGrant(_text(body, "device_code"), _text(body, "user_code"), body["verification_uri"], _integer(body, "expires_in"), _integer(body, "interval"))

    def exchange(self, device_code: str) -> GithubTokens:
        """Submit the private device code for an expiring access/refresh pair.

        Pending/slow-down and failures raise classified ProviderError; callers enforce
        polling admission and must not expose the supplied code or returned tokens.
        """
        return self._tokens({"client_id": self.client_id, "device_code": device_code, "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})

    def refresh(self, refresh_token: str) -> GithubTokens:
        """Exchange a device-originated refresh token without sending a client secret.

        Successful rotation returns a new pair; the application must retain/read it
        back before reporting success. Unknown outcomes do not prove the old token
        remains reusable.
        """
        return self._tokens({"client_id": self.client_id, "refresh_token": refresh_token, "grant_type": "refresh_token"})

    def _tokens(self, form: dict) -> GithubTokens:
        """Parse a bearer token response into redacted values with epoch-second expiries.

        Args:
            form: Exchange or refresh grant fields, confined to the HTTPS request body.

        Raises:
            ProviderError: OAuth outcome or required token/type/expiry fields are invalid.

        This returns values only; protected persistence and rotation recovery belong
        to the application/store boundaries.
        """
        body, _ = self._request("https://github.com/login/oauth/access_token", form=form)
        self._oauth_error(body)
        if not isinstance(body.get("token_type"), str) or body["token_type"].lower() != "bearer":
            raise ProviderError("invalid_response")
        now = self._now()
        try:
            return GithubTokens(_text(body, "access_token"), _text(body, "refresh_token"), now + _integer(body, "expires_in"), now + _integer(body, "refresh_token_expires_in"))
        except OverflowError:
            raise ProviderError("invalid_response") from None

    @staticmethod
    def _oauth_error(body: dict) -> None:
        """Translate an OAuth error object into safe application failure/backoff vocabulary.

        Payload error descriptions are not exposed. A valid supplied positive interval
        becomes a retry hint; absent error fields return normally.

        Raises:
            ProviderError: Any OAuth error or malformed error classification is present.
        """
        if "error" not in body:
            return
        if not isinstance(body["error"], str):
            raise ProviderError("invalid_response")
        kinds = {"authorization_pending": "pending", "slow_down": "slow_down", "expired_token": "expired", "token_expired": "expired", "access_denied": "denied", "incorrect_device_code": "invalid", "bad_refresh_token": "revoked", "incorrect_client_credentials": "configuration", "device_flow_disabled": "configuration"}
        interval = body.get("interval", 0)
        raise ProviderError(kinds.get(body["error"], "invalid_response"), interval if type(interval) is int and interval > 0 else 0)

    def user(self, access_token: str) -> GithubUser:
        """Read the actual authorizing user's stable numeric identity and observed login.

        The result is not inferred from owner choice, email or organization membership.
        Invalid identity fields and transport failures raise ProviderError.
        """
        body, _ = self._request("https://api.github.com/user", token=access_token)
        return GithubUser(_integer(body, "id"), _text(body, "login"))

    def owners(self, access_token: str, app_id: int) -> tuple[GithubOwner, ...]:
        """Discover eligible owner accounts through all accessible App-installation pages.

        Args:
            access_token: Backend-held authorizing-user credential.
            app_id: Verified App identity whose unsuspended installations are eligible.

        Returns:
            Native personal/organization owners in observed order, without a business
            sorting guarantee; a successful empty result is an empty tuple.

        Raises:
            ProviderError: Malformed/missing pagination, duplicate owners, unsafe next
                links, page cap, timeout/backoff or unavailable provider evidence.

        Each page requests at most 100 rows; at most 100 pages are attempted. The
        nominal 45-second budget is checked before pages, not after a final response,
        so it is not a hard elapsed-time guarantee. Foreign/suspended installations
        are excluded; no repository browser or membership-based inference is used.
        """
        owners = {}
        deadline = self._monotonic() + 45
        page = 1
        seen = 0
        for _ in range(100):
            if self._monotonic() >= deadline:
                raise ProviderError("unavailable")
            body, links = self._request(f"https://api.github.com/user/installations?per_page=100&page={page}", token=access_token, timeout=min(10, deadline - self._monotonic()))
            rows = body.get("installations")
            if not isinstance(rows, list) or len(rows) > 100 or type(body.get("total_count")) is not int or body["total_count"] < 0:
                raise ProviderError("invalid_response")
            seen += len(rows)
            for row in rows:
                if not isinstance(row, dict):
                    raise ProviderError("invalid_response")
                if _integer(row, "app_id") != app_id or row.get("suspended_at") is not None:
                    continue
                account = row.get("account")
                if not isinstance(account, dict) or account.get("type") not in ("User", "Organization"):
                    raise ProviderError("invalid_response")
                owner = GithubOwner(_integer(row, "id"), _integer(account, "id"), _text(account, "login"), "user" if account["type"] == "User" else "organization")
                if owner.github_id in owners:
                    raise ProviderError("invalid_response")
                owners[owner.github_id] = owner
            next_links = re.findall(r'<([^>]+)>;\s*rel="next"', links)
            if not next_links:
                if seen < body["total_count"]:
                    raise ProviderError("invalid_response")
                return tuple(owners.values())
            if len(next_links) != 1:
                raise ProviderError("invalid_response")
            next_url = urlsplit(next_links[0])
            query = parse_qs(next_url.query)
            if next_url.scheme != "https" or next_url.netloc != "api.github.com" or next_url.path != "/user/installations" or query.get("page") != [str(page + 1)] or next_url.fragment:
                raise ProviderError("invalid_response")
            page += 1
        raise ProviderError("unavailable")  # Never return a silently truncated list.


def _integer(body: dict, key: str) -> int:
    """Require a positive, non-boolean integer within the signed 64-bit range.

    Raises:
        ProviderError: A required provider field is absent or outside that shape.
    """
    value = body.get(key)
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise ProviderError("invalid_response")
    return value


def _text(body: dict, key: str) -> str:
    """Require bounded nonblank provider text while preserving the original string.

    Raises:
        ProviderError: A required value is absent, non-text, blank or over 1024 characters.

    This is boundary payload validation, not a general domain string policy.
    """
    value = body.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > 1024:
        raise ProviderError("invalid_response")
    return value

"""Public-client GitHub App device flow; fixed HTTPS origins, no redirects."""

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
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GithubAuthorization:
    def __init__(self, client_id: str, slug: str, *, opener=None, now: Callable[[], float] = time.time, monotonic: Callable[[], float] = time.monotonic):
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
        body, _ = self._request(f"https://api.github.com/apps/{self.slug}")
        if body.get("client_id") != self.client_id or body.get("slug") != self.slug:
            raise ProviderError("configuration")
        return GithubApp(_integer(body, "id"), self.client_id, self.slug)

    def begin(self) -> DeviceGrant:
        body, _ = self._request("https://github.com/login/device/code", form={"client_id": self.client_id, "scope": "offline_access"})
        self._oauth_error(body)
        if body.get("verification_uri") != "https://github.com/login/device":
            raise ProviderError("invalid_response")
        return DeviceGrant(_text(body, "device_code"), _text(body, "user_code"), body["verification_uri"], _integer(body, "expires_in"), _integer(body, "interval"))

    def exchange(self, device_code: str) -> GithubTokens:
        return self._tokens({"client_id": self.client_id, "device_code": device_code, "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})

    def refresh(self, refresh_token: str) -> GithubTokens:
        return self._tokens({"client_id": self.client_id, "refresh_token": refresh_token, "grant_type": "refresh_token"})

    def _tokens(self, form: dict) -> GithubTokens:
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
        if "error" not in body:
            return
        if not isinstance(body["error"], str):
            raise ProviderError("invalid_response")
        kinds = {"authorization_pending": "pending", "slow_down": "slow_down", "expired_token": "expired", "token_expired": "expired", "access_denied": "denied", "incorrect_device_code": "invalid", "bad_refresh_token": "revoked", "incorrect_client_credentials": "configuration", "device_flow_disabled": "configuration"}
        interval = body.get("interval", 0)
        raise ProviderError(kinds.get(body["error"], "invalid_response"), interval if type(interval) is int and interval > 0 else 0)

    def user(self, access_token: str) -> GithubUser:
        body, _ = self._request("https://api.github.com/user", token=access_token)
        return GithubUser(_integer(body, "id"), _text(body, "login"))

    def owners(self, access_token: str, app_id: int) -> tuple[GithubOwner, ...]:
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
    value = body.get(key)
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise ProviderError("invalid_response")
    return value


def _text(body: dict, key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > 1024:
        raise ProviderError("invalid_response")
    return value

"""Fixed dashboard-only GitHub GET scope and one bounded action reader."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from typing import Any, Protocol
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

from lighthouse.adapters.github.transport import MAX_BODY, ORIGIN, Held, Response

_NUMBER = re.compile(r"[1-9][0-9]{0,18}")
_NAME = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_LINK = re.compile(r'<([^>]+)>\s*;\s*rel="([a-z]+)"(?:\s*,\s*|\s*$)')


def number(value: object) -> int:
    if type(value) is not int or not 0 < value < 2**63:
        raise Held("invalid-provider-evidence")
    return value


def object_row(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise Held("invalid-provider-evidence")
    return value


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Held("invalid-provider-evidence")
    return result


def _parse(url: str) -> tuple[str, dict[str, str]]:
    if (not url.startswith(ORIGIN + "/") or len(url) > 2048 or "#" in url
            or any(ord(c) <= 32 for c in url)):
        raise Held("invalid-provider-destination")
    try:
        split = urlsplit(url)
        pairs = parse_qsl(split.query, keep_blank_values=True, strict_parsing=True, max_num_fields=5)
    except ValueError:
        raise Held("invalid-provider-destination") from None
    result = dict(pairs)
    if split.netloc != "api.github.com" or len(result) != len(pairs):
        raise Held("invalid-provider-destination")
    return split.path, result


@dataclass(frozen=True)
class DashboardScope:
    """Only this registered repository plus the already-observed inspected resource."""

    repository: str
    integration: str
    selection: tuple[str, int] | None = None

    @property
    def root(self) -> str:
        return f"/repos/{self.repository}"

    @property
    def branch(self) -> str:
        return "/branches/" + quote(self.integration, safe="")

    def target(self, url: str) -> str:
        if not _NAME.fullmatch(self.repository) or any(x in {".", ".."} for x in self.repository.split("/")):
            raise Held("invalid-provider-destination")
        path, query = _parse(url)
        suffix = path.removeprefix(self.root)
        if not path.startswith(self.root):
            raise Held("invalid-provider-destination")
        expected: dict[str, str] = {}
        limit = 0
        if self.selection is None:
            if suffix in {"", self.branch}:
                pass
            elif suffix in {"/issues", "/pulls"}:
                state = query.get("state", "")
                if state == "open":
                    expected, limit = {"state": "open"}, 5
                elif state == "closed" and suffix == "/pulls":
                    expected, limit = {"state": "closed", "sort": "updated", "direction": "desc"}, 1
                else:
                    raise Held("invalid-provider-destination")
            else:
                raise Held("invalid-provider-destination")
        else:
            kind, selected = self.selection
            if kind not in {"issues", "pulls"} or not _NUMBER.fullmatch(str(number(selected))):
                raise Held("invalid-provider-destination")
            resource = f"/{kind}/{selected}"
            if suffix in {"", resource}:
                pass
            elif kind == "pulls" and suffix == resource + "/reviews":
                limit = 5
            else:
                raise Held("invalid-provider-destination")
        if limit:
            page = query.get("page", "")
            if len(page) != 1 or not page.isascii() or not page.isdecimal() or not 1 <= int(page) <= limit:
                raise Held("invalid-provider-destination")
            expected |= {"page": page, "per_page": "100"}
        if query != expected:
            raise Held("invalid-provider-destination")
        return path + ("?" + urlencode(query) if query else "")


class Transport(Protocol):
    def get(self, url: str, *, etag: str | None, timeout: float, max_bytes: int | None = None) -> Response: ...


@dataclass(frozen=True)
class PageSeries:
    rows: tuple[dict[str, Any], ...]
    complete: bool


class ReadAction:
    """One deadline and byte/GET limits across branch, detail and pagination reads."""

    def __init__(self, scope: DashboardScope, transport: Transport, *, clock: Callable[[], float] = monotonic) -> None:
        self.scope, self.transport, self.clock = scope, transport, clock
        self.deadline = clock() + 10
        self.requests = self.bytes = 0
        self._repository_id: int | None = None
        self._stopped = False

    def read(self, suffix: str, **params: str) -> tuple[object, str | None]:
        url = ORIGIN + self.scope.root + suffix + ("?" + urlencode(params) if params else "")
        self.scope.target(url)
        timeout = min(3.0, self.deadline - self.clock())
        if self._stopped or timeout <= 0 or self.requests >= 20 or self.bytes >= 8_000_000:
            raise Held("provider-budget")
        try:
            self.requests += 1
            start = self.clock()
            maximum = min(MAX_BODY, 8_000_000 - self.bytes)
            answer = self.transport.get(url, etag=None, timeout=timeout, max_bytes=maximum)
            if self.clock() >= min(self.deadline, start + timeout):
                raise Held("provider-timeout")
            self.bytes += len(answer.body)
            if not answer.complete or len(answer.body) > maximum:
                raise Held("provider-budget")
            if answer.status == 429 or (answer.status == 403 and (
                answer.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in answer.headers
            )):
                raise Held("rate-limited")
            if answer.status != 200 or not answer.body:
                raise Held("provider-unavailable")
            return json.loads(answer.body, object_pairs_hook=_unique), answer.headers.get("link")
        except Held:
            self._stopped = True
            raise
        except Exception:
            self._stopped = True
            raise Held("provider-unavailable") from None

    def detail(self, suffix: str) -> dict[str, Any]:
        value, link = self.read(suffix)
        if link is not None:
            raise Held("invalid-provider-evidence")
        return object_row(value)

    def pages(self, suffix: str, limit: int, **params: str) -> PageSeries:
        rows: list[dict[str, Any]] = []
        seen: set[int] = set()
        for page in range(1, limit + 1):
            query = {**params, "page": str(page), "per_page": "100"}
            value, link = self.read(suffix, **query)
            if not isinstance(value, list) or len(value) > 100:
                raise Held("invalid-provider-evidence")
            for item in value:
                row = object_row(item)
                key = number(row.get("id"))
                if key in seen:
                    raise Held("duplicate-provider-evidence")
                seen.add(key)
                rows.append(row)
            if not self._next(link, suffix, {**query, "page": str(page + 1)}):
                return PageSeries(tuple(rows), True)
        return PageSeries(tuple(rows), False)

    def _next(self, link: str | None, suffix: str, query: dict[str, str]) -> bool:
        if link is None:
            return False
        matches = list(_LINK.finditer(link))
        if not matches or "".join(row[0] for row in matches) != link:
            raise Held("invalid-pagination")
        next_urls = [row[1] for row in matches if row[2] == "next"]
        if len(next_urls) > 1:
            raise Held("invalid-pagination")
        if not next_urls:
            return False
        path, actual = _parse(next_urls[0])
        if actual != query:
            raise Held("invalid-pagination")
        if path == self.scope.root + suffix:
            return True
        alias = re.fullmatch(r"/repositories/([1-9][0-9]{0,18})" + re.escape(suffix), path)
        if not alias:
            raise Held("invalid-pagination")
        if self._repository_id is None:
            repo = self.detail("")
            if repo.get("full_name") != self.scope.repository:
                raise Held("invalid-pagination")
            self._repository_id = number(repo.get("id"))
        if alias[1] != str(self._repository_id):
            raise Held("invalid-pagination")
        return True

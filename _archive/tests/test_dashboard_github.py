"""Source-shaped, injected HTTPS through the dashboard composition; never call GitHub."""

import json
from dataclasses import replace
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from test_dashboard import NOW, config
from test_dashboard_local import recorded_fixture
from test_dashboard_server import HEADER, request, running, selection

from lighthouse.adapters.dashboard_selection import load_selection
from lighthouse.adapters.github.dashboard_inventory import DashboardGitHub
from lighthouse.adapters.github.dashboard_reads import DashboardScope, ReadAction
from lighthouse.adapters.github.transport import ORIGIN, Held, Response
from lighthouse.adapters.sqlite.ledger import SQLiteLedger
from lighthouse.domain.workflow import Outcome

REPO = "example-org/alpha"
BASE = f"{ORIGIN}/repos/{REPO}"
HEAD = "a" * 40
REF = "LIGHTHOUSE_DASHBOARD_READ_ALPHA"
TOKEN = "inert-fake-token"
WHEN = "2026-11-27T13:02:30Z"


def resource(kind, num, state="open", **extra):
    data = {"id": num + 9000, "number": num, "url": f"{BASE}/{kind}/{num}", "title": "<em>literal title</em>",
            "state": state, "body": "private-payload-sentinel", **extra}
    if kind == "pulls":
        data = {"head": {"sha": HEAD}, "base": {"ref": "development", "repo": {"full_name": REPO}},
                "draft": False, "merged_at": None, "user": {"id": 103},
                "merge_commit_sha": "b" * 40, **data}
    return data


def review(num, actor, head, state, issued=WHEN):
    return {"id": num, "user": {"id": actor, "login": "synthetic-lead" if actor == 102 else "other"},
            "commit_id": head, "state": state, "submitted_at": issued, "pull_request_url": f"{BASE}/pulls/8",
            "body": "private-review-sentinel"}


class Wire:
    def __init__(self):
        self.calls = []
        self.mode = "normal"
        self.pr_state = "open"
        self.review_rows = [review(11, 102, HEAD, "APPROVED"), review(12, 102, "c" * 40, "CHANGES_REQUESTED"),
                            review(13, 101, HEAD, "CHANGES_REQUESTED"), review(14, 102, HEAD, "DISMISSED")]

    def get(self, url, *, etag=None, timeout, max_bytes=None):
        self.calls.append((url, timeout, max_bytes))
        assert etag is None and 0 < timeout <= 3 and 0 < max_bytes <= 2_000_000 and url.startswith(BASE + "/")
        query = parse_qs(urlsplit(url).query)
        path = urlsplit(url).path.split("/repos/" + REPO)[1]
        link = {}
        if self.mode == "rate-limit":
            return Response(429, {"retry-after": "15"})
        if path == "/issues":
            if self.mode == "empty":
                rows = []
            elif query["page"] == ["1"]:
                dest = BASE if self.mode != "foreign-link" else "https://example.invalid"
                link = {"link": f'<{dest}/issues?state=open&page=2&per_page=100>; rel="next"'}
                rows = [resource("issues", 7), resource("issues", 8, pull_request={"url": f"{BASE}/pulls/8"})]
            elif self.mode == "duplicate":
                rows = [resource("issues", 7)]
            else:
                rows = [resource("issues", 9)]
        elif path == "/pulls":
            if self.mode == "empty":
                rows = []
            elif query["state"] == ["open"]:
                rows = [resource("pulls", 8, body=f"Lighthouse-Issue: {REPO}#7")]
            else:
                rows = [resource("pulls", 4, "closed", merged_at=WHEN), resource("pulls", 5, "closed")]
        elif path == "/branches/development":
            rows = {"name": "development", "commit": {"sha": HEAD}}
        elif path == "/issues/7":
            rows = resource("issues", 7)
        elif path == "/pulls/8":
            rows = resource("pulls", 8, self.pr_state, body=f"Lighthouse-Issue: {REPO}#7")
        elif path == "/pulls/8/reviews":
            rows = self.review_rows
        else:
            raise AssertionError("unexpected-synthetic-target")
        return Response(200, link, json.dumps(rows).encode())


def test_composed_gets_only_after_explicit_refresh_and_inspection(tmp_path: Path) -> None:
    projects = load_selection(selection(tmp_path))
    projects = (replace(projects[0], github_read_ref=REF), projects[1])
    path = tmp_path / "alpha.sqlite"
    ledger = SQLiteLedger.initialize(path)
    recorded_fixture(ledger, phase=Outcome.AWAIT_OWNER)
    before = path.read_bytes()
    wire = Wire()
    resolved = []

    def resolve(reference):
        resolved.append(reference)
        return TOKEN

    def transport(scope, token):
        assert scope.repository == REPO and token == TOKEN
        return wire

    with running(projects, github=DashboardGitHub(resolve, transport)) as server:
        for route in ("/", "/api/projects", "/api/projects/alpha", "/api/projects/beta"):
            assert request(server, route, headers=HEADER)[0] == 200
        assert not resolved and not wire.calls
        route = "/api/projects/alpha/github"
        assert request(server, route, headers={})[0] == 403
        assert request(server, route, method="POST", headers=HEADER)[0] == 405
        assert request(server, route + "/issues/7", headers=HEADER)[2].find(b"resource-unavailable") != -1
        assert not resolved and not wire.calls
        encoded = request(server, route, headers=HEADER)[2]
        view = json.loads(encoded)
        assert resolved == [REF]
        assert len(wire.calls) == 5
        assert {item["number"] for item in view["github"]["issues"]["resources"]} == {7, 9}
        assert view["github"]["issues"]["complete"] and view["github"]["pulls"]["complete"]
        assert [item["number"] for item in view["github"]["merged"]["resources"]] == [4]
        assert view["github"]["currency"]["revision"] == HEAD and view["github"]["currency"]["state"] == "unknown"
        assert view["ledger"]["phase"] == "await-owner"
        assert all(x not in encoded for x in (TOKEN.encode(), REF.encode(), b"private-payload-sentinel"))
        assert request(server, route + "/pulls/6", headers=HEADER)[2].find(b"resource-unavailable") != -1
        assert len(wire.calls) == 5
        detail = json.loads(request(server, route + "/pulls/8", headers=HEADER)[2])["inspection"]
        assert detail["association"] == "managed-ledger-link"
        assert detail["review_state"] == "approved-without-verified-merge-readiness"
        assert [r["number"] for r in detail["reviews"] if r["current"]] == [11]
        assert len(wire.calls) == 8
        wire.pr_state = "closed"
        closed = json.loads(request(server, route + "/pulls/8", headers=HEADER)[2])["inspection"]
        assert closed["review_state"] == "closed-without-merge"
        assert closed["resource"]["merged_at"] is None
        missing = json.loads(request(server, "/api/projects/beta/github", headers=HEADER)[2])["github"]
        assert missing["error"] == "read-capability-unavailable"
        assert resolved == [REF, REF, REF]
    assert path.read_bytes() == before and not (tmp_path / "beta.sqlite").exists()


@pytest.mark.parametrize("mode", ["empty", "foreign-link", "duplicate", "rate-limit"])
def test_collection_scope_and_incomplete_fake_evidence(mode: str) -> None:
    wire = Wire()
    wire.mode = mode
    source = DashboardGitHub(lambda _: TOKEN, lambda *args: wire)
    view = source.inventory(config().registration(), REF, lambda: NOW, lambda *args: "unknown")
    if mode == "empty":
        assert view.issues and view.issues.complete and not view.issues.resources
        assert view.pulls and view.pulls.complete and not view.pulls.resources
    else:
        assert view.issues is None and view.error == "inventory-incomplete"
        assert all("example.invalid" not in call[0] for call in wire.calls)
        if mode == "rate-limit":
            assert len(wire.calls) == 1


def test_review_conflict_remains_unknown_and_foreign_evidence_rejected() -> None:
    wire = Wire()
    source = DashboardGitHub(lambda _: TOKEN, lambda *args: wire)
    wire.review_rows.append(review(15, 102, HEAD, "CHANGES_REQUESTED"))
    def lookup():
        return source.inspect(config().registration(), REF, ("pulls", 8), lambda: NOW, None)
    assert lookup().review_state == "conflicting-review-evidence"
    wire.review_rows[-1]["pull_request_url"] = f"{ORIGIN}/repos/another/repo/pulls/8"
    with pytest.raises(Held, match="invalid-provider-evidence"):
        lookup()


def test_budget_uses_one_deadline_and_counts_synthetic_read_limits() -> None:
    scope = DashboardScope(REPO, "development")
    now = 0.0
    budgets = []

    class Slow:
        def get(self, url, *, etag, timeout, max_bytes):
            nonlocal now
            budgets.append(timeout)
            now += 2.8
            return Response(200, {}, b"{}")

    bounded = ReadAction(scope, Slow(), clock=lambda: now)
    for _ in range(3):
        bounded.detail("")
    with pytest.raises(Held, match="provider-timeout"):
        bounded.detail("")
    with pytest.raises(Held, match="provider-budget"):
        bounded.detail("")
    assert budgets[:3] == [3, 3, 3] and 1.5 < budgets[-1] < 1.7

    class Payload:
        length = 2

        def get(self, url, *, etag, timeout, max_bytes):
            return Response(200, {}, b"{}".ljust(self.length, b" "))

    wire = Payload()
    action = ReadAction(scope, wire, clock=lambda: 0.0)
    for _ in range(20):
        action.detail("")
    with pytest.raises(Held, match="provider-budget"):
        action.detail("")
    assert action.requests == 20
    wire.length = 2_000_000
    action = ReadAction(scope, wire, clock=lambda: 0.0)
    for _ in range(4):
        action.detail("")
    with pytest.raises(Held, match="provider-budget"):
        action.detail("")
    assert action.bytes == 8_000_000
    wire.length += 1
    with pytest.raises(Held, match="provider-budget"):
        ReadAction(scope, wire, clock=lambda: 0.0).detail("")


def test_collection_caps_canonical_alias_and_independent_closed_sample() -> None:
    class Paged(Wire):
        def get(self, url, *, etag=None, timeout, max_bytes=None):
            split = urlsplit(url)
            query = parse_qs(split.query)
            if split.path == "/repos/" + REPO:
                self.calls.append((url, timeout, max_bytes))
                return Response(200, {}, json.dumps({"full_name": REPO, "id": 42}).encode())
            if split.path == "/repos/" + REPO + "/issues":
                self.calls.append((url, timeout, max_bytes))
                page = int(query["page"][0])
                next_url = f"{ORIGIN}/repositories/42/issues?state=open&page={page + 1}&per_page=100"
                return Response(200, {"link": f'<{next_url}>; rel="next"'},
                                json.dumps([resource("issues", 20 + page)]).encode())
            if split.path == "/repos/" + REPO + "/pulls" and query["state"] == ["closed"]:
                self.calls.append((url, timeout, max_bytes))
                next_url = BASE + "/pulls?state=closed&sort=updated&direction=desc&page=2&per_page=100"
                return Response(200, {"link": f'<{next_url}>; rel="next"'},
                                json.dumps([resource("pulls", 4, "closed", merged_at=WHEN)]).encode())
            return super().get(url, etag=etag, timeout=timeout, max_bytes=max_bytes)

    wire = Paged()
    source = DashboardGitHub(lambda _: TOKEN, lambda *args: wire)
    view = source.inventory(config().registration(), REF, lambda: NOW, lambda *args: "unknown")
    assert view.issues and len(view.issues.resources) == 5 and not view.issues.complete
    assert view.merged and len(view.merged.resources) == 1 and not view.merged.complete
    assert view.pulls and view.pulls.complete
    assert [call[0] for call in wire.calls].count(BASE) == 1
    assert all("/repositories/" not in call[0] for call in wire.calls)
    assert not any("/pulls?state=closed" in call[0] and "page=2" in call[0] for call in wire.calls)

"""Exercise the assembled board with typed and actual read-only HTTP sources."""

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from test_dashboard import NOW, BadLedger, config
from test_dashboard_github import REF, TOKEN, Wire
from test_dashboard_server import HEADER, request, running, selection

from lighthouse.adapters.dashboard_selection import load_selection
from lighthouse.adapters.github.dashboard_inventory import DashboardGitHub
from lighthouse.application.dashboard import Currency, DashboardQuery, LedgerEvidence
from lighthouse.application.dashboard_board import Category, RecordedWork
from lighthouse.application.dashboard_console import assemble
from lighthouse.application.dashboard_inventory import (
    Inspection,
    InventoryView,
    Resource,
    ResourceList,
    Review,
)
from lighthouse.domain.workflow import Outcome

HEAD = "a" * 40
REPO = "https://github.com/example-org/alpha"


def issue(number, **kw):
    return Resource(number, "Issue fixture", f"{REPO}/issues/{number}", True, **kw)


def pull(number, **kw):
    return Resource(number, "Pull fixture", f"{REPO}/pull/{number}", kw.pop("open", True),
                    head=kw.pop("head", HEAD), author=103, base="development", **kw)


def collection(items, *, complete=True, stale=False, older=0):
    return ResourceList(NOW - timedelta(seconds=older), complete, tuple(items), "fixture", stale)


def local(outcome=None, tracked=None):
    class Ledger:
        def snapshot(self, _registration):
            return LedgerEvidence(outcome, "fixture", outcome is Outcome.AWAIT_OWNER, tracked)

    return DashboardQuery(config(), Ledger() if outcome else BadLedger()).read(NOW)


def lookup(board, key):
    return next(card for card in board.cards if card.key == key)


def test_board_does_not_invent_issue_or_review_with_missing_partial_evidence() -> None:
    selection = InventoryView(
        collection([issue(1, blocked=True), issue(2, blocked=None), issue(3, blocked=False)]),
        collection([pull(10, issue=2), pull(11), pull(12, issue=89)]),
        collection([pull(20, open=False, merged_at=NOW, issue=84)], complete=False),
    )
    result = assemble(local(), selection, (), NOW)
    assert lookup(result, "issue-1").category is Category.BACKLOG
    linked = lookup(result, "issue-2")
    assert linked.category is Category.UNCLASSIFIED and linked.reason == "review-metadata-unobserved"
    assert linked.review_state == "review-metadata-unobserved" and linked.reviews == ()
    unlinked = lookup(result, "pull-11")
    assert unlinked.kind == "pull" and unlinked.issue is None and unlinked.pull is not None
    assert unlinked.number == 11 and unlinked.association == "unlinked" and unlinked.category is Category.UNCLASSIFIED
    assert lookup(result, "pull-12").issue is None
    done = lookup(result, "pull-20")
    assert done.category is Category.COMPLETED and done.reason == "provider-confirmed-pr-merge-only" and done.issue is None
    assert [(m.value, m.complete) for m in result.metrics] == [(3, True), (3, True), (1, False), (1, False),
                                                               (None, False)]


@pytest.mark.parametrize(("outcome", "category"), [
    (Outcome.IMPLEMENTING, Category.IMPLEMENTATION), (Outcome.REVIEWING, Category.AWAITING_REVIEW),
    (Outcome.REVISE, Category.CHANGES_REQUESTED), (Outcome.AWAIT_OWNER, Category.AWAITING_OWNER),
])
def test_recorded_classification_remains_qualified_when_reviews_unknown(outcome, category) -> None:
    record = RecordedWork(2, outcome, 10, HEAD, owner_hold=outcome is Outcome.AWAIT_OWNER)
    inventory = InventoryView(collection([issue(2)]), collection([pull(10, issue=2)]))
    board = assemble(local(outcome, record), inventory, (), NOW)
    card = lookup(board, "issue-2")
    assert card.category is category and card.association == "managed-ledger-link"
    assert card.review_state == "review-metadata-unobserved"
    assert board.metrics[-1].value == int(outcome is Outcome.AWAIT_OWNER)


def test_exact_head_only_stale_and_conflicting_associations() -> None:
    current = pull(10, issue=2)
    review = Review(3, 102, "lead", HEAD, "CHANGES_REQUESTED", True, f"{current.url}#pullrequestreview-3", NOW)
    detail = Inspection(current, NOW, "manual-or-bootstrap-link", "current-head-changes-requested", (review,))
    inventory = InventoryView(collection([issue(2)]), collection([current]))
    card = lookup(assemble(local(), inventory, (detail,), NOW), "issue-2")
    assert card.category is Category.CHANGES_REQUESTED and card.reviews[0].current
    changed = replace(inventory, pulls=collection([replace(current, head="b" * 40)]))
    card = lookup(assemble(local(), changed, (detail,), NOW), "issue-2")
    assert card.reason == "review-metadata-unobserved" and not card.reviews
    stale = replace(inventory, pulls=collection([current], stale=True))
    card = lookup(assemble(local(), stale, (detail,), NOW), "issue-2")
    assert card.category is Category.UNCLASSIFIED and card.review_state == "historical-review-evidence"
    assert not card.reviews[0].current
    conflict = replace(inventory, pulls=collection([current, pull(11, issue=2)]))
    board = assemble(local(), conflict, (detail,), NOW)
    assert lookup(board, "issue-2").reason == "conflicting-evidence"
    assert {c.key for c in board.cards} == {"issue-2", "pull-10", "pull-11"}


def test_http_caches_only_same_binding_observations_without_auto_inspection(tmp_path: Path) -> None:
    class ProjectionWire(Wire):
        head = HEAD

        def get(self, url, **kwargs):
            response = super().get(url, **kwargs)
            if response.status != 200:
                return response
            payload = json.loads(response.body)
            rows = payload if isinstance(payload, list) else [payload]
            for row in rows:
                if "head" in row:
                    row["head"]["sha"] = self.head
                if "/issues/" in row.get("url", ""):
                    row["labels"] = [{"name": "lighthouse:blocked"}] if row["number"] == 7 else []
            return replace(response, body=json.dumps(payload).encode())

    projects = load_selection(selection(tmp_path))
    wire = ProjectionWire()
    provider = DashboardGitHub(lambda _: TOKEN, lambda *args: wire)
    base = "/api/projects/alpha"
    with running((replace(projects[0], github_read_ref=REF), projects[1]), github=provider) as server:
        def data(route):
            status, _, body = request(server, route, headers=HEADER)
            assert status == 200
            assert TOKEN.encode() not in body and REF.encode() not in body
            return json.loads(body)

        assert data(base)["console"]["cards"] == [] and not wire.calls
        fresh = data(base + "/github")
        card = next(c for c in fresh["console"]["cards"] if c["key"] == "issue-7")
        assert card["review_state"] == "review-metadata-unobserved" and card["category"] == "unclassified"
        blocked = fresh["console"]["metrics"][3]
        assert blocked["value"] == 1 and blocked["complete"]
        assert len(wire.calls) == 5
        inspected = data(base + "/github/pulls/8")
        card = next(c for c in inspected["console"]["cards"] if c["key"] == "issue-7")
        assert card["reason"] == "approval-without-verified-merge-readiness" and card["reviews"][0]["current"]
        assert data(base)["console"] == inspected["console"] and len(wire.calls) == 8
        assert data("/api/projects/beta")["console"]["cards"] == [] and len(wire.calls) == 8
        wire.head = "b" * 40
        mutated = data(base + "/github")
        card = next(c for c in mutated["console"]["cards"] if c["key"] == "issue-7")
        assert card["head"] == wire.head and card["reviews"] == [] and len(wire.calls) == 13
        wire.mode = "rate-limit"
        cached = data(base + "/github")
        assert cached["console"]["metrics"][0]["state"] == Currency.STALE
        assert cached["console"]["metrics"][0]["observed"] == fresh["console"]["metrics"][0]["observed"]
        assert len(wire.calls) == 14
    assert not (tmp_path / "alpha.sqlite").exists() and not (tmp_path / "beta.sqlite").exists()


def test_http_issue_inspection_overlays_matching_card_but_not_inventory_totals(tmp_path: Path) -> None:
    from test_dashboard_github import BASE, resource

    from lighthouse.adapters.github.transport import Response

    class Changes(Wire):
        def get(self, url, **settings):
            if url == f"{BASE}/issues/9":
                self.calls.append((url, settings["timeout"], settings["max_bytes"]))
                item = resource("issues", 9, "closed", title="Retitled and closed",
                                labels=[{"name": "lighthouse:blocked"}])
                return Response(200, {}, json.dumps(item).encode())
            return super().get(url, **settings)

    alpha, beta = load_selection(selection(tmp_path))
    source = Changes()
    provider = DashboardGitHub(lambda _: TOKEN, lambda *args: source)
    with running((replace(alpha, github_read_ref=REF), beta), github=provider) as server:
        href = "/api/projects/alpha/github"
        before = json.loads(request(server, href, headers=HEADER)[2])
        after = json.loads(request(server, href + "/issues/9", headers=HEADER)[2])
        assert after["inspection"]["resource"]["open"] is False
        old = next(c for c in before["console"]["cards"] if c["key"] == "issue-9")
        new = next(c for c in after["console"]["cards"] if c["key"] == "issue-9")
        assert old["category"] == "backlog" and old["issue"]["open"]
        assert new["category"] == "unclassified" and new["reason"] == "issue-closed-since-inventory"
        assert new["issue"]["open"] is False and new["issue"]["blocked"] is True
        assert new["title"] == "Retitled and closed"
        assert before["console"]["metrics"] == after["console"]["metrics"]
        viewed = json.loads(request(server, href.removesuffix("/github"), headers=HEADER)[2])
        assert viewed["console"] == after["console"] and len(source.calls) == 6


def test_failed_pr_reinspection_returns_only_affected_card_as_historical(tmp_path: Path) -> None:
    alpha, beta = load_selection(selection(tmp_path))
    source = Wire()
    provider = DashboardGitHub(lambda _: TOKEN, lambda *args: source)
    with running((replace(alpha, github_read_ref=REF), beta), github=provider) as server:
        href = "/api/projects/alpha/github"
        request(server, href, headers=HEADER)
        target = href + "/pulls/8"
        before = json.loads(request(server, target, headers=HEADER)[2])
        source.mode = "rate-limit"
        failed = json.loads(request(server, target, headers=HEADER)[2])
        assert failed["inspection"] is None and failed["inspection_error"] == "resource-unavailable"
        old = next(c for c in before["console"]["cards"] if c["key"] == "issue-7")
        new = next(c for c in failed["console"]["cards"] if c["key"] == "issue-7")
        assert old["reviews"][0]["current"] and not old["stale"]
        assert new["stale"] and new["review_state"] == "historical-review-evidence"
        assert not any(r["current"] for r in new["reviews"])
        assert old["review_observed"] == new["review_observed"]
        def others(result):
            return [c for c in result["console"]["cards"] if c["key"] != "issue-7"]
        assert others(before) == others(failed)

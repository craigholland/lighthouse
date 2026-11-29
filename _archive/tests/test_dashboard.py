"""Typed dashboard projections are observational and fail quietly."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lighthouse.adapters.dashboard_local import LocalConfiguration, LocalLedger
from lighthouse.application.dashboard import (
    Activation,
    ActivationReceipt,
    Currency,
    DashboardQuery,
    Inventory,
)
from lighthouse.application.dashboard_board import (
    Category,
    IssueEvidence,
    PullEvidence,
    RecordedWork,
    ReviewEvidence,
    classify,
)
from lighthouse.domain.workflow import Outcome, Verdict

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
HEAD = "a" * 40
OPEN = PullEvidence(9, HEAD, True, False)
CHANGE = ReviewEvidence(102, 9, HEAD, Verdict.CHANGES, True)
APPROVE = replace(CHANGE, verdict=Verdict.APPROVED)


@pytest.mark.parametrize(("issue", "work", "complete", "expected", "reason"), [
    (IssueEvidence(1, True), None, True, Category.BACKLOG, "observed-open-issue"),
    (IssueEvidence(1, True, replace(OPEN, draft=True)), None, True, Category.BACKLOG, "observed-open-issue"),
    (None, RecordedWork(1, Outcome.IMPLEMENTING), False, Category.IMPLEMENTATION, "last-recorded-implementation"),
    (IssueEvidence(1, True, OPEN), None, True, Category.AWAITING_REVIEW, "provider-only"),
    (None, RecordedWork(1, Outcome.REVIEW), False, Category.AWAITING_REVIEW, "last-recorded-review"),
    (IssueEvidence(1, True, OPEN, (CHANGE,)), None, True, Category.CHANGES_REQUESTED,
     "provider-current-head-lead-review"),
    (None, RecordedWork(1, Outcome.REVISE), False, Category.CHANGES_REQUESTED, "last-recorded-revision"),
    (IssueEvidence(1, True, OPEN, (APPROVE,)), RecordedWork(1, Outcome.AWAIT_OWNER, 9, HEAD), True,
     Category.AWAITING_OWNER, "last-recorded-owner-disposition"),
    (None, RecordedWork(1, Outcome.COMPLETE), False, Category.COMPLETED, "last-recorded-completion"),
    (IssueEvidence(1, False, replace(OPEN, open=False, merged=True)), None, True, Category.COMPLETED,
     "provider-confirmed-merge"),
    (IssueEvidence(1, True, OPEN, (APPROVE,)), None, True, Category.UNCLASSIFIED,
     "approval-without-verified-merge-readiness"),
    (IssueEvidence(1, False, replace(OPEN, open=False)), None, True, Category.UNCLASSIFIED, "closed-without-merge"),
    (IssueEvidence(1, False), None, True, Category.UNCLASSIFIED, "insufficient-evidence"),
    (IssueEvidence(1, True, OPEN), None, False, Category.UNCLASSIFIED, "insufficient-evidence"),
    (IssueEvidence(1, True, OPEN, (APPROVE, CHANGE)), None, True, Category.UNCLASSIFIED, "conflicting-evidence"),
    (IssueEvidence(1, True, OPEN), RecordedWork(1, Outcome.REVIEW, 9, "b" * 40), True,
     Category.UNCLASSIFIED, "conflicting-evidence"),
    (IssueEvidence(1, True, OPEN, (replace(CHANGE, head="b" * 40), replace(CHANGE, effective=False),
                                  replace(CHANGE, actor=101))), None, True, Category.AWAITING_REVIEW,
     "provider-only"),
])
def test_qualified_board(issue, work, complete, expected, reason) -> None:
    result = classify(issue, work, lead=102, complete=complete)
    assert (result.category, result.qualification) == (expected, reason)
    if issue and len(issue.reviews) == 3:
        assert result.current_review is None and len(result.historical_reviews) == 3


def config(project: str = "alpha") -> LocalConfiguration:
    return LocalConfiguration(ROOT / "config/examples/service.toml", ROOT / f"profiles/examples/{project}.toml")


class BadLedger:
    def snapshot(self, project):
        raise RuntimeError("private-diagnostic-sentinel X:/credential-alias")


class Provider:
    def __init__(self, result: Inventory) -> None:
        self.result = result

    def inventory(self, repository: str) -> Inventory:
        return self.result


@pytest.mark.parametrize(("lag", "failed", "complete", "expected", "count"), [
    (0, False, True, Currency.CURRENT, 0),
    (0, False, False, Currency.CURRENT, 0),
    (299, False, True, Currency.CURRENT, 0),
    (300, False, True, Currency.STALE, 0),
    (0, True, True, Currency.STALE, 0),
    (None, True, True, Currency.UNAVAILABLE, None),
    (-5, False, True, Currency.UNAVAILABLE, None),
])
def test_freshness_and_counts(lag, failed, complete, expected, count) -> None:
    success = NOW - timedelta(seconds=lag) if lag is not None else None
    result = Inventory("example-org/alpha", NOW, success, complete, failed, ())
    view = DashboardQuery(config(), BadLedger(), Provider(result)).read(NOW)
    assert view.provider.state is expected and view.observed_issue_count == count
    assert view.issue_count_is_lower_bound is (not complete)
    assert view.ledger is None and view.ledger_source.state is Currency.UNAVAILABLE
    assert "private-diagnostic-sentinel" not in repr(view)


def test_matching_activation_independent_of_inactive_profile() -> None:
    alpha = config()
    reg = alpha.registration()
    receipt = ActivationReceipt(reg.identity.project, reg.identity.repository, reg.fingerprint, True, NOW)
    for record, expected in (
        (None, Activation.UNKNOWN), (receipt, Activation.ACTIVE), (replace(receipt, active=False), Activation.INACTIVE),
        (replace(receipt, project="wrong"), Activation.UNKNOWN), (replace(receipt, fingerprint="wrong"), Activation.UNKNOWN),
        (replace(receipt, recorded_at=NOW + timedelta(seconds=1)), Activation.UNKNOWN),
    ):
        view = DashboardQuery(replace(alpha, receipt=record), BadLedger()).read(NOW)
        assert view.project and view.project.project == "alpha"
        assert view.activation is expected and view.provider.state is Currency.UNAVAILABLE
        assert all(x not in repr(view) for x in ("ref:alpha", "X:/synthetic", reg.fingerprint))
    view = DashboardQuery(config("beta"), BadLedger()).read(NOW)
    assert view.project and view.project.project == "beta"


def test_source_failure_is_unavailable_without_diagnostics(tmp_path: Path) -> None:
    class Hostile:
        def registration(self):
            raise RuntimeError("private-diagnostic-sentinel")

        def inventory(self, _repository):
            raise RuntimeError("private-diagnostic-sentinel")

    invalid = LocalConfiguration(tmp_path / "private-diagnostic-sentinel", tmp_path / "another")
    for source in (Hostile(), invalid):
        view = DashboardQuery(source, BadLedger()).read(NOW)
        assert view.project is None and view.configuration.state is Currency.UNAVAILABLE
        assert "private-diagnostic-sentinel" not in repr(view)
    result = DashboardQuery(config(), BadLedger(), Hostile()).read(NOW)
    assert result.observed_issue_count is None and "private-diagnostic-sentinel" not in repr(result)
    missing = tmp_path / "missing.sqlite"
    assert DashboardQuery(config(), LocalLedger(missing)).read(NOW).ledger is None
    assert not missing.exists()


def test_untrusted_head_is_not_exported_and_links_are_canonical() -> None:
    sentinel = "private-diagnostic-sentinel"
    issue = IssueEvidence(1, True, replace(OPEN, head=sentinel), (replace(CHANGE, head=sentinel),))
    inventory = Inventory("example-org/alpha", NOW, NOW, True, False, (issue,))
    view = DashboardQuery(config(), BadLedger(), Provider(inventory)).read(NOW)
    assert view.project
    assert view.project.issue_url(1) == "https://github.com/example-org/alpha/issues/1"
    assert view.project.pull_url(9) == "https://github.com/example-org/alpha/pull/9"
    assert view.project.issue_url(True) is None
    assert view.board[0].category is Category.UNCLASSIFIED
    assert view.board[0].head is None and view.board[0].historical_reviews == ()
    assert sentinel not in repr(view)

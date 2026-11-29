"""Qualified, non-authoritative board projection over explicit observations."""

import re
from dataclasses import dataclass
from enum import StrEnum

from lighthouse.domain.workflow import Outcome, Verdict


class Category(StrEnum):
    BACKLOG = "backlog"
    IMPLEMENTATION = "implementation"
    AWAITING_REVIEW = "awaiting-review"
    CHANGES_REQUESTED = "changes-requested"
    AWAITING_OWNER = "awaiting-owner"
    COMPLETED = "completed"
    UNCLASSIFIED = "unclassified"


@dataclass(frozen=True)
class PullEvidence:
    """One attributed pull; its caller has already identified its issue linkage."""

    number: int
    head: str
    open: bool
    draft: bool
    merged: bool = False


@dataclass(frozen=True)
class ReviewEvidence:
    """A normalized review, including attribution, exact head and effectiveness."""

    actor: int
    pull: int
    head: str
    verdict: Verdict
    effective: bool


@dataclass(frozen=True)
class IssueEvidence:
    """An observed issue and optional linked PR; no guessed associations."""

    number: int
    open: bool
    pull: PullEvidence | None = None
    reviews: tuple[ReviewEvidence, ...] = ()
    conflicted: bool = False
    reviews_observed: bool = True


@dataclass(frozen=True)
class RecordedWork:
    """Ledger disposition with an explicit current-profile attribution check."""

    issue: int
    outcome: Outcome
    pull: int | None = None
    head: str | None = None
    owner_hold: bool = False
    binding_matches: bool = True


@dataclass(frozen=True)
class BoardItem:
    """Read-only view with separate ledger and provider evidence."""

    issue: int
    category: Category
    qualification: str
    pull: int | None
    recorded: Outcome | None
    issue_open: bool | None
    pull_open: bool | None
    merged: bool | None
    current_review: Verdict | None
    historical_reviews: tuple[ReviewEvidence, ...]
    head: str | None
    recorded_binding_matches: bool | None


_RECORDED = {
    Outcome.IMPLEMENT: (Category.IMPLEMENTATION, "last-recorded-implementation"),
    Outcome.IMPLEMENTING: (Category.IMPLEMENTATION, "last-recorded-implementation"),
    Outcome.REVIEW: (Category.AWAITING_REVIEW, "last-recorded-review"),
    Outcome.REVIEWING: (Category.AWAITING_REVIEW, "last-recorded-review"),
    Outcome.REVISE: (Category.CHANGES_REQUESTED, "last-recorded-revision"),
    Outcome.AWAIT_OWNER: (Category.AWAITING_OWNER, "last-recorded-owner-disposition"),
    Outcome.COMPLETE: (Category.COMPLETED, "last-recorded-completion"),
}


_UNFINISHED = (_RECORDED.keys() - {Outcome.COMPLETE}) | {Outcome.HOLD}
_SHA = re.compile(r"[0-9a-f]{40}")


def classify(
    issue: IssueEvidence | None, recorded: RecordedWork | None, *, lead: int, complete: bool,
) -> BoardItem:
    """Classify only evidence for a single issue; conflicts never imply permission."""
    number = issue.number if issue else (recorded.issue if recorded else None)
    if number is None or (recorded is not None and number != recorded.issue):
        raise ValueError("invalid board association")
    pull = issue.pull if issue else None
    invalid_pull = pull is not None and (
        type(pull.number) is not int or pull.number <= 0 or not _SHA.fullmatch(pull.head)
    )
    if invalid_pull:
        pull = None
    reviews = tuple(r for r in issue.reviews if _SHA.fullmatch(r.head)
                    and type(r.actor) is int and r.actor > 0 and type(r.pull) is int and r.pull > 0) if issue else ()
    current = tuple(
        r for r in reviews
        if pull and r.actor == lead and r.pull == pull.number and r.head == pull.head
        and r.effective and r.verdict in {Verdict.APPROVED, Verdict.CHANGES}
    )
    verdicts = {r.verdict for r in current}
    verdict = next(iter(verdicts)) if len(verdicts) == 1 else None
    fallback = (Category.UNCLASSIFIED, "insufficient-evidence")
    projection = _RECORDED.get(recorded.outcome) if recorded else None
    conflict = bool(
        invalid_pull or issue and issue.conflicted or len(verdicts) > 1 or pull and pull.open and pull.merged
        or complete and issue and not issue.open and (not pull or not pull.merged)
        and recorded and recorded.outcome in _UNFINISHED
        or recorded and pull and (
            (recorded.pull is not None and recorded.pull != pull.number)
            or (recorded.head is not None and recorded.head != pull.head)
            or (recorded.outcome is Outcome.COMPLETE and pull.open)
            or (pull.merged and recorded.outcome in _UNFINISHED)
            or (recorded.outcome is Outcome.REVISE and verdict is Verdict.APPROVED)
            or (recorded.outcome is Outcome.AWAIT_OWNER and verdict is Verdict.CHANGES)
        )
    )
    if conflict:
        category, reason = Category.UNCLASSIFIED, "conflicting-evidence"
    elif recorded and not recorded.binding_matches:
        category, reason = Category.UNCLASSIFIED, "recorded-profile-binding-mismatch"
    elif pull and pull.merged:
        category, reason = Category.COMPLETED, "provider-confirmed-merge"
    elif pull and not pull.open:
        category, reason = Category.UNCLASSIFIED, "closed-without-merge"
    elif pull and pull.open and verdict is Verdict.CHANGES:
        category, reason = Category.CHANGES_REQUESTED, "provider-current-head-lead-review"
    elif recorded and recorded.owner_hold:
        category, reason = Category.AWAITING_OWNER, "recorded-owner-hold"
    elif recorded and recorded.outcome is Outcome.HOLD:
        category, reason = Category.UNCLASSIFIED, "recorded-hold"
    elif projection is not None:
        category, reason = projection
    elif verdict is Verdict.APPROVED:
        category, reason = Category.UNCLASSIFIED, "approval-without-verified-merge-readiness"
    elif pull and pull.open and not pull.draft and not (issue and issue.reviews_observed):
        category, reason = Category.UNCLASSIFIED, "review-metadata-unobserved"
    elif pull and pull.open and not pull.draft and complete:
        category, reason = Category.AWAITING_REVIEW, "provider-only"
    elif issue and issue.open:
        category, reason = (Category.BACKLOG, "observed-open-issue") if complete else fallback
    else:
        category, reason = fallback
    return BoardItem(
        number, category, reason, pull.number if pull else (recorded.pull if recorded else None),
        recorded.outcome if recorded else None, issue.open if issue else None,
        pull.open if pull else None, pull.merged if pull else None, verdict,
        tuple(review for review in reviews if review not in current),
        pull.head if pull else (recorded.head if recorded else None),
        recorded.binding_matches if recorded else None,
    )

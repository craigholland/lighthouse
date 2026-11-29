"""Assemble read-only workflow cards and metrics from attributed observations."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from lighthouse.application.dashboard import Currency, ProjectView
from lighthouse.application.dashboard_board import (
    Category,
    IssueEvidence,
    PullEvidence,
    RecordedWork,
    ReviewEvidence,
    classify,
)
from lighthouse.application.dashboard_inventory import (
    Inspection,
    InventoryView,
    Resource,
    ResourceList,
    Review,
)
from lighthouse.domain.workflow import Outcome, Verdict


@dataclass(frozen=True)
class Metric:
    name: str
    value: int | None
    state: Currency
    complete: bool
    observed: datetime | None
    scope: str


@dataclass(frozen=True)
class Card:
    """Public issue or PR identity and projection; never fabricate an association."""

    key: str
    category: Category
    reason: str
    title: str
    kind: str
    number: int
    url: str | None
    issue: Resource | None
    pull: Resource | None
    association: str
    head: str | None = None
    review_state: str = "not-applicable"
    reviews: tuple[Review, ...] = ()
    observed: datetime | None = None
    stale: bool = False
    recorded: Outcome | None = None
    owner_hold: bool = False
    cleanup: str | None = None
    remote: str | None = None
    inspection: str | None = None
    review_observed: datetime | None = None


@dataclass(frozen=True)
class Console:
    metrics: tuple[Metric, ...]
    cards: tuple[Card, ...]


def _state(observed: datetime, now: datetime, stale: bool = False) -> Currency:
    return Currency.STALE if stale or now - observed >= timedelta(minutes=5) or observed > now else Currency.CURRENT


def _count(name: str, source: ResourceList | None, now: datetime, scope: str, *, blocked: bool = False) -> Metric:
    if source is None or blocked and source.resources and all(item.blocked is None for item in source.resources):
        return Metric(name, None, Currency.UNAVAILABLE, False, None, scope)
    count = sum(item.blocked is True for item in source.resources) if blocked else len(source.resources)
    complete = source.complete and (not blocked or all(item.blocked is not None for item in source.resources))
    return Metric(name, count, _state(source.observed, now, source.stale), complete, source.observed, scope)


def _detail(
    pull: Resource | None, inspections: dict[int, Inspection], now: datetime,
) -> tuple[Inspection | None, bool]:
    if pull is None or (observed := inspections.get(pull.number)) is None:
        return None, False
    current = observed.resource
    if (current.head, current.issue, current.base, current.author) != (pull.head, pull.issue, pull.base, pull.author):
        return None, False
    stale = _state(observed.observed, now, observed.stale) is Currency.STALE
    if (current.open, current.draft, current.merged_at) != (pull.open, pull.draft, pull.merged_at):
        return None, not stale
    return observed, False


def _pull_evidence(pull: Resource | None) -> PullEvidence | None:
    if pull is None or pull.head is None:
        return None
    return PullEvidence(pull.number, pull.head, pull.open, pull.draft, pull.merged_at is not None)


def _public_reviews(detail: Inspection | None, qualified: bool) -> tuple[Review, ...]:
    return tuple(replace(row, current=False) if not qualified else row for row in detail.reviews) if detail else ()


def _reviews(detail: Inspection | None, qualified: bool) -> tuple[ReviewEvidence, ...]:
    if detail is None or not qualified:
        return ()
    return tuple(
        ReviewEvidence(r.actor, detail.resource.number, r.head,
                       {"APPROVED": Verdict.APPROVED, "CHANGES_REQUESTED": Verdict.CHANGES}.get(r.verdict, Verdict.OTHER),
                       r.current)
        for r in detail.reviews
    )


def _qualify_issue(
    issue: Resource | None, pull: Resource | None, work: RecordedWork | None, detail: Inspection | None,
    *, lead: int, complete: bool, stale: bool, review_current: bool, conflict: bool,
) -> tuple[Category, str]:
    if issue:
        if stale:
            if work is None:
                return Category.UNCLASSIFIED, "stale-provider-evidence"
            item = classify(None, work, lead=lead, complete=False)
        else:
            item = classify(
                IssueEvidence(issue.number, issue.open, _pull_evidence(pull), _reviews(detail, review_current),
                              conflict, review_current),
                work, lead=lead, complete=complete,
            )
    else:
        assert work is not None
        item = classify(None, work, lead=lead, complete=False)
    return item.category, item.qualification


def assemble(
    local: ProjectView, inventory: InventoryView, inspections: tuple[Inspection, ...], now: datetime,
) -> Console:
    """Group already observed evidence. This function never queries or changes any source."""
    ledger = local.ledger
    work = ledger.work if ledger else None
    held = ledger is not None and (ledger.owner_hold or ledger.phase is Outcome.HOLD)
    metrics = (
        _count("Open issues", inventory.issues, now, "All labels; embedded PRs excluded"),
        _count("Open pull requests", inventory.pulls, now, "All open PRs on the selected repository"),
        _count("Sampled merges", inventory.merged, now, "One recent closed-PR page; not a lifetime count"),
        _count("Open issues with blocked label", inventory.issues, now, "Configured blocked label; not a work hold",
               blocked=True),
        Metric("Recorded workflow holds", int(held) if ledger is not None else None, local.ledger_source.state,
               ledger is not None, local.ledger_source.success, "Selected existing ledger; not runtime activity"),
    )
    identity = local.project
    if identity is None:
        return Console(metrics, ())
    roles = {role.name: role.account_id for role in identity.roster}
    issue_rows = inventory.issues.resources if inventory.issues else ()
    issues = {row.number: row for row in issue_rows}
    snapshots: dict[int, tuple[Resource, ResourceList]] = {}
    conflicts: set[int] = set()
    for snapshot in (inventory.pulls, inventory.merged):
        if snapshot is not None:
            for resource in snapshot.resources:
                if resource.number in snapshots:
                    conflicts.add(resource.number)
                else:
                    snapshots[resource.number] = resource, snapshot
    by_issue: dict[int, list[tuple[Resource, ResourceList]]] = {}
    for resource, source in snapshots.values():
        if resource.issue is not None and resource.issue in issues:
            by_issue.setdefault(resource.issue, []).append((resource, source))
    by_pull_detail = {detail.resource.number: detail for detail in inspections if detail.resource.head is not None}
    by_issue_detail = {detail.resource.number: detail for detail in inspections if detail.resource.head is None}
    claimed: set[int] = set()
    cards: list[Card] = []

    def source_state(source: ResourceList | None) -> Currency:
        return _state(source.observed, now, source.stale) if source else Currency.UNAVAILABLE

    def review_for(pull: Resource | None, stale: bool) -> tuple[Inspection | None, bool, str, bool]:
        detail, conflict = _detail(pull, by_pull_detail, now)
        current = bool(detail and not stale and _state(detail.observed, now, detail.stale) is Currency.CURRENT)
        state = detail.review_state if current and detail else (
            "historical-review-evidence" if detail else "review-metadata-unobserved" if pull else "not-applicable"
        )
        return detail, current, state, conflict or bool(current and detail and "conflicting" in detail.review_state)

    issue_ids = issues.keys() | ({work.issue} if work else set())
    for number in sorted(issue_ids):
        listed, saved = issues.get(number), work if work and work.issue == number else None
        issue = listed
        inspected_issue = by_issue_detail.get(number)
        if (listed and inspected_issue and inventory.issues and inspected_issue.resource.url == listed.url
                and inspected_issue.observed >= inventory.issues.observed):
            issue = inspected_issue.resource
        else:
            inspected_issue = None
        candidates = by_issue.get(number, [])
        pull, pull_source = candidates[0] if len(candidates) == 1 else (None, None)
        observed = (inspected_issue.observed if inspected_issue else
                    inventory.issues.observed if issue and inventory.issues else local.ledger_source.success)
        if observed and pull_source:
            observed = min(observed, pull_source.observed)
        issue_stale = (_state(inspected_issue.observed, now, inspected_issue.stale) is Currency.STALE
                       if inspected_issue else bool(issue and source_state(inventory.issues) is Currency.STALE))
        provider_stale = issue_stale or bool(pull and source_state(pull_source) is Currency.STALE)
        detail, review_current, review_state, disagreement = review_for(pull, provider_stale)
        conflict = len(candidates) > 1 or disagreement or bool(pull and pull.number in conflicts)
        complete = bool(inventory.issues and inventory.issues.complete and (
            pull is not None or inventory.pulls and inventory.pulls.complete
            and source_state(inventory.pulls) is Currency.CURRENT
        ))
        category, reason = _qualify_issue(issue, pull, saved, detail, lead=roles["lead"], complete=complete,
                                          stale=provider_stale, review_current=review_current, conflict=conflict)
        if (inspected_issue and listed and listed.open and issue and not issue.open and not provider_stale
                and category is Category.UNCLASSIFIED and reason == "insufficient-evidence"):
            reason = "issue-closed-since-inventory"
        if pull:
            claimed.add(pull.number)
        managed = (saved and saved.binding_matches and pull and saved.pull == pull.number
                   and saved.head in (None, pull.head) and pull.author == roles["implementer"]
                   and pull.base == identity.integration and not conflict and not provider_stale)
        association = ("managed-ledger-link" if managed else "manual-or-bootstrap-link" if pull
                       else "recorded-work" if saved else "provider-only")
        inspection = (f"pulls/{pull.number}" if pull else f"issues/{number}" if issue else None)
        cards.append(Card(
            f"issue-{number}", category, reason, issue.title if issue else f"Issue #{number}",
            "issue", number, issue.url if issue else identity.issue_url(number), issue, pull, association,
            pull.head if pull else None, review_state, _public_reviews(detail, review_current), observed,
            provider_stale or bool(detail and not review_current) or bool(saved and local.ledger_source.state is Currency.STALE),
            saved.outcome if saved else None, bool(saved and saved.owner_hold),
            ledger.cleanup if saved and ledger else None, ledger.remote if saved and ledger else None, inspection,
            detail.observed if detail else None,
        ))

    for number, (pull, source) in sorted(snapshots.items()):
        if number in claimed:
            continue
        stale = source_state(source) is Currency.STALE
        detail, review_current, review_state, disagreement = review_for(pull, stale)
        conflict = number in conflicts or disagreement or len(by_issue.get(pull.issue or 0, ())) > 1
        category, reason = Category.UNCLASSIFIED, (
            "conflicting-evidence" if conflict else "stale-provider-evidence" if stale else (
                "closed-without-merge" if not pull.open and pull.merged_at is None else
                "unobserved-related-issue" if pull.issue is not None else "unlinked-pull-request"
            )
        )
        if not conflict and not stale and pull.merged_at is not None:
            category, reason = Category.COMPLETED, "provider-confirmed-pr-merge-only"
        cards.append(Card(
            f"pull-{number}", category, reason, pull.title, "pull", number, pull.url, None, pull,
            "referenced-issue-not-observed" if pull.issue is not None and pull.issue not in issues else
            "conflicting-association" if conflict else "unlinked",
            pull.head, review_state, _public_reviews(detail, review_current), source.observed,
            stale or bool(detail and not review_current), inspection=f"pulls/{number}",
            review_observed=detail.observed if detail else None,
        ))
    return Console(metrics, tuple(cards))

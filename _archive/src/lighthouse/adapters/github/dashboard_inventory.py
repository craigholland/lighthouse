"""GitHub dashboard inventory and review mapping from allowlisted source facts."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from time import monotonic
from typing import Any

from lighthouse.adapters.github.dashboard_reads import (
    DashboardScope,
    ReadAction,
    Transport,
    number,
    object_row,
)
from lighthouse.adapters.github.transport import ORIGIN, Held, HTTPSGet
from lighthouse.application.dashboard import Registration
from lighthouse.application.dashboard_board import RecordedWork
from lighthouse.application.dashboard_inventory import (
    Inspection,
    IntegrationCurrency,
    InventoryView,
    Resource,
    ResourceList,
    Review,
)

_SHA = re.compile(r"[0-9a-f]{40}")
_LOGIN = re.compile(r"[A-Za-z0-9_-]{1,60}(?:\[bot\])?")
_VERDICTS = {"APPROVED", "CHANGES_REQUESTED", "COMMENTED", "DISMISSED", "PENDING"}
_LINK = re.compile(r"^Lighthouse-Issue: ([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#([1-9][0-9]{0,18})$")


def revision(value: object) -> str:
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise Held("invalid-provider-evidence")
    return value


def timestamp(value: object) -> datetime:
    if not isinstance(value, str) or len(value) > 50:
        raise Held("invalid-provider-evidence")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise Held("invalid-provider-evidence")
    return parsed


def _association(text: object, repository: str) -> int | None:
    if not isinstance(text, str) or len(text) > 64_000:
        return None
    markers = [line for line in text.splitlines() if line.startswith("Lighthouse-Issue:")]
    if len(markers) != 1:
        return None
    match = _LINK.fullmatch(markers[0])
    return number(int(match[2])) if match and match[1] == repository else None


def _resource(
    row: dict[str, Any], repository: str, kind: str, expected: int | None = None, *, blocked_label: str = "",
) -> Resource:
    item = number(row.get("number"))
    if ((expected is not None and item != expected)
            or row.get("url") != f"{ORIGIN}/repos/{repository}/{kind}/{item}"
            or row.get("state") not in ("open", "closed") or not isinstance(row.get("title"), str)):
        raise Held("invalid-provider-evidence")
    opened = row["state"] == "open"
    title = row["title"][:240]
    if kind == "issues":
        if "pull_request" in row:
            raise Held("invalid-provider-evidence")
        labels = row.get("labels")
        blocked = None
        if isinstance(labels, list) and all(isinstance(label, dict) and isinstance(label.get("name"), str)
                                           for label in labels):
            blocked = any(label["name"].casefold() == blocked_label.casefold() for label in labels)
        return Resource(item, title, f"https://github.com/{repository}/issues/{item}", opened, blocked=blocked)
    base = object_row(row.get("base"))
    if (object_row(base.get("repo")).get("full_name") != repository or not isinstance(base.get("ref"), str)
            or not re.fullmatch(r"[A-Za-z0-9_.\-/]{1,250}", base["ref"]) or type(row.get("draft")) is not bool):
        raise Held("invalid-provider-evidence")
    merged_at = timestamp(row["merged_at"]) if row.get("merged_at") is not None else None
    if ((opened and merged_at is not None) or
            ("merged" in row and (type(row["merged"]) is not bool or row["merged"] != (merged_at is not None)))):
        raise Held("contradictory-provider-evidence")
    return Resource(item, title, f"https://github.com/{repository}/pull/{item}", opened, row["draft"],
                    revision(object_row(row.get("head")).get("sha")), merged_at,
                    _association(row.get("body"), repository), number(object_row(row.get("user")).get("id")),
                    base["ref"])


def _records(rows: tuple[dict[str, Any], ...], profile: Registration, kind: str, opened: bool) -> tuple[Resource, ...]:
    current = tuple(_resource(row, profile.identity.repository, kind, blocked_label=profile.blocked_label) for row in rows
                    if kind != "issues" or "pull_request" not in row)
    if len({item.number for item in current}) != len(current) or any(item.open != opened for item in current):
        raise Held("contradictory-provider-evidence")
    return current


def _review(row: dict[str, Any], target: Resource) -> Review:
    user = object_row(row.get("user"))
    numeric = number(row.get("id"))
    login = user.get("login")
    state = row.get("state")
    if not isinstance(state, str) or state not in _VERDICTS or row.get("pull_request_url") != (
        target.url.replace("https://github.com/", f"{ORIGIN}/repos/").replace("/pull/", "/pulls/")
    ):
        raise Held("invalid-provider-evidence")
    return Review(numeric, number(user.get("id")), login if isinstance(login, str) and _LOGIN.fullmatch(login) else None,
                  revision(row.get("commit_id")), state, False, f"{target.url}#pullrequestreview-{numeric}",
                  timestamp(row.get("submitted_at")))


class DashboardGitHub:
    """Manual inventory/inspection with one read-only capability and no durable cache."""

    def __init__(
        self, resolve: Callable[[str], str | None],
        factory: Callable[[DashboardScope, str], Transport] = HTTPSGet,
        *, monotonic_clock: Callable[[], float] = monotonic,
    ) -> None:
        self._resolve, self._factory, self._monotonic = resolve, factory, monotonic_clock

    def _action(self, profile: Registration, reference: str | None, selected: tuple[str, int] | None = None) -> ReadAction:
        if reference is None:
            raise Held("read-capability-unavailable")
        try:
            bearer = self._resolve(reference)
            if (not isinstance(bearer, str) or len(bearer) > 1024
                    or not re.fullmatch(r"[A-Za-z0-9_.-]{1,1024}", bearer)):
                raise ValueError
            scope = DashboardScope(profile.identity.repository, profile.identity.integration, selected)
            return ReadAction(scope, self._factory(scope, bearer), clock=self._monotonic)
        except Exception:
            raise Held("read-capability-unavailable") from None

    def inventory(
        self, profile: Registration, reference: str | None, clock: Callable[[], datetime],
        verify_definition: Callable[[str, float], str],
    ) -> InventoryView:
        try:
            action = self._action(profile, reference)
        except Held:
            return InventoryView(error="read-capability-unavailable")
        outcomes: dict[str, ResourceList] = {}
        error: str | None = None
        for key, suffix, state, limit in (
            ("issues", "/issues", "open", 5), ("pulls", "/pulls", "open", 5),
            ("merged", "/pulls", "closed", 1),
        ):
            try:
                ordering = {"sort": "updated", "direction": "desc"} if key == "merged" else {}
                items = action.pages(suffix, limit, state=state, **ordering)
                full = _records(items.rows, profile, suffix[1:], state == "open")
                if key == "merged":
                    opened = {p.number for p in outcomes["pulls"].resources} if "pulls" in outcomes else set()
                    if opened & {p.number for p in full}:
                        del outcomes["pulls"]
                        raise Held("contradictory-provider-evidence")
                    full = tuple(p for p in full if p.merged_at is not None)
                outcomes[key] = ResourceList(clock(), items.complete, full, key)
            except (Held, ValueError, OverflowError):
                error = "inventory-incomplete"
        currency = None
        try:
            raw = action.detail(action.scope.branch)
            if raw.get("name") != profile.identity.integration:
                raise Held("invalid-provider-evidence")
            sha = revision(object_row(raw.get("commit")).get("sha"))
            remaining = action.deadline - action.clock()
            state = verify_definition(sha, remaining) if remaining > 0 else "unknown"
            currency = IntegrationCurrency(clock(), sha, state if action.clock() < action.deadline else "unknown")
        except (OSError, Held, ValueError, OverflowError):
            error = "inventory-incomplete"
        return InventoryView(outcomes.get("issues"), outcomes.get("pulls"), outcomes.get("merged"), currency, error)

    def inspect(
        self, profile: Registration, reference: str | None, known: tuple[str, int], clock: Callable[[], datetime],
        work: RecordedWork | None,
    ) -> Inspection:
        action = self._action(profile, reference, known)
        kind, target = known
        path = f"/{kind}/{target}"
        raw = action.detail(path)
        resource = _resource(raw, profile.identity.repository, kind, target, blocked_label=profile.blocked_label)
        if kind == "issues":
            return Inspection(resource, clock(), "provider-only", "not-applicable")
        lead = next(item.account_id for item in profile.identity.roster if item.name == "lead")
        implementer = next(item.account_id for item in profile.identity.roster if item.name == "implementer")
        record = action.pages(path + "/reviews", 5)
        if not record.complete:
            raise Held("review-evidence-incomplete")
        rows = tuple(_review(row, resource) for row in record.rows if row.get("state") != "PENDING")
        check = _resource(action.detail(path), profile.identity.repository, kind, target)
        if check != resource:
            raise Held("provider-resource-drift")
        eligible = tuple(r for r in rows if r.actor == lead and r.head == resource.head
                         and r.verdict in {"APPROVED", "CHANGES_REQUESTED"})
        latest_time = max((row.submitted for row in eligible), default=None)
        latest = tuple(r for r in eligible if r.submitted == latest_time)
        conflicting = len({r.verdict for r in latest}) > 1
        current = max(latest, key=lambda r: r.number) if latest and not conflicting else None
        if resource.merged_at is not None:
            state = "provider-confirmed-merge"
        elif not resource.open:
            state = "closed-without-merge"
        elif conflicting:
            state = "conflicting-review-evidence"
        elif current and current.verdict == "APPROVED":
            state = "approved-without-verified-merge-readiness"
        elif current:
            state = "current-head-changes-requested"
        elif resource.draft:
            state = "draft-no-execution-inferred"
        else:
            state = "no-effective-current-head-verdict"
        managed = bool(work and work.binding_matches and work.pull == target and resource.issue == work.issue
                       and resource.author == implementer and resource.base == profile.identity.integration
                       and (work.head is None or work.head == resource.head))
        association = "managed-ledger-link" if managed else "manual-or-bootstrap-link" if resource.issue else "unlinked"
        return Inspection(resource, clock(), association, state, tuple(replace(r, current=r == current) for r in rows))

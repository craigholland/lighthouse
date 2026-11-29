"""Read-only application queries over explicitly selected sources."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol

from lighthouse.application.dashboard_board import (
    BoardItem,
    Category,
    IssueEvidence,
    RecordedWork,
    classify,
)
from lighthouse.domain.workflow import Outcome


class Currency(StrEnum):
    CURRENT = "current"
    STALE = "stale"
    UNAVAILABLE = "unavailable"


class Activation(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Freshness:
    """Scope-local timestamps; a failure preserves last successful observation."""

    observed: datetime
    success: datetime | None
    complete: bool | None
    state: Currency

    @classmethod
    def assess(
        cls, now: datetime, observed: datetime, last_success: datetime | None, complete: bool, *, failed: bool,
    ) -> Freshness:
        """Five minutes without success or any failed refresh makes retained data stale."""
        if (any(t.tzinfo is None or t.utcoffset() is None for t in (now, observed))
                or observed > now or last_success is None or last_success.tzinfo is None
                or last_success.utcoffset() is None or last_success > observed):
            return cls(now, None, None, Currency.UNAVAILABLE)
        stale = failed or now - last_success >= timedelta(minutes=5)
        return cls(observed, last_success, complete, Currency.STALE if stale else Currency.CURRENT)


@dataclass(frozen=True)
class ActivationReceipt:
    """Optional recorded evidence matched to the same repository and configuration."""

    project: str
    repository: str
    fingerprint: str
    active: bool
    recorded_at: datetime


@dataclass(frozen=True)
class Role:
    """Configured identity only; no process availability is implied."""

    name: str
    account_id: int
    login: str | None = None


@dataclass(frozen=True)
class ProjectIdentity:
    """Allowlisted configuration facts, never a raw profile or local binding."""

    project: str
    repository: str
    integration: str
    release: str
    roster: tuple[Role, ...]
    approved_revision: str | None = None
    approved_digest: str | None = None
    selected_base: str | None = None

    def issue_url(self, issue: int) -> str | None:
        """Link to a positive GitHub issue number in this validated repository."""
        return self._resource_url("issues", issue)

    def pull_url(self, pull: int) -> str | None:
        """Link to a positive GitHub pull number in this validated repository."""
        return self._resource_url("pull", pull)

    def _resource_url(self, route: str, number: int) -> str | None:
        return f"https://github.com/{self.repository}/{route}/{number}" if type(number) is int and number > 0 else None


@dataclass(frozen=True)
class Registration:
    """Private query input: the fingerprint binds receipts but is not exported."""

    identity: ProjectIdentity
    fingerprint: str
    blocked_label: str = "lighthouse:blocked"


@dataclass(frozen=True)
class LedgerEvidence:
    """Existing read-only ledger disposition with no write interface."""

    phase: Outcome
    status: str | None
    owner_hold: bool
    work: RecordedWork | None = None
    cleanup: str | None = None
    remote: str | None = None


@dataclass(frozen=True)
class Inventory:
    """Normalized repository observation, never a provider payload or write port."""

    repository: str
    observed: datetime
    last_success: datetime | None
    complete: bool
    failed: bool
    issues: tuple[IssueEvidence, ...]


class ConfigurationSource(Protocol):
    def registration(self) -> Registration: ...
    def activation(self) -> ActivationReceipt | None: ...


class LedgerSource(Protocol):
    def snapshot(self, project: Registration) -> LedgerEvidence: ...


class InventorySource(Protocol):
    def inventory(self, repository: str) -> Inventory: ...


@dataclass(frozen=True)
class ProjectView:
    """A project dashboard, including missing or separately qualified evidence."""

    project: ProjectIdentity | None
    configuration: Freshness
    activation: Activation
    activation_recorded_at: datetime | None
    ledger: LedgerEvidence | None
    ledger_source: Freshness
    provider: Freshness
    observed_issue_count: int | None
    issue_count_is_lower_bound: bool
    board: tuple[BoardItem, ...]


def _activation(
    source: ConfigurationSource, registration: Registration, now: datetime,
) -> tuple[Activation, datetime | None]:
    try:
        record = source.activation()
        if (record and (record.project, record.repository, record.fingerprint)
            == (registration.identity.project, registration.identity.repository, registration.fingerprint)
            and type(record.active) is bool and record.recorded_at.utcoffset() is not None
            and record.recorded_at <= now):
            return (Activation.ACTIVE if record.active else Activation.INACTIVE), record.recorded_at
    except Exception:
        # Outer source failures are unavailable, never exception text or inferred activation.
        pass
    return Activation.UNKNOWN, None


class DashboardQuery:
    """Compose explicitly selected ports, never initialize or evaluate workflow."""

    def __init__(
        self, configuration: ConfigurationSource, ledger: LedgerSource, provider: InventorySource | None = None,
    ) -> None:
        self._configuration = configuration
        self._ledger = ledger
        self._provider = provider

    def read(self, now: datetime) -> ProjectView:
        """Read selected project evidence at explicit aware time; no automatic refresh."""
        if now.utcoffset() is None:
            raise ValueError("dashboard requires aware observation time")
        unavailable = Freshness(now, None, None, Currency.UNAVAILABLE)
        current = Freshness(now, now, True, Currency.CURRENT)
        try:
            registration = self._configuration.registration()
        except Exception:
            return ProjectView(None, unavailable, Activation.UNKNOWN, None, None, unavailable,
                               unavailable, None, False, ())
        identity = registration.identity
        activation, activation_time = _activation(self._configuration, registration, now)
        try:
            ledger = self._ledger.snapshot(registration)
        except Exception:
            ledger = None
        try:
            inventory = self._provider.inventory(identity.repository) if self._provider else None
            provider = (Freshness.assess(now, inventory.observed, inventory.last_success,
                                         inventory.complete, failed=inventory.failed)
                        if inventory and inventory.repository == identity.repository else unavailable)
        except Exception:
            provider, inventory = unavailable, None

        if provider.state is Currency.UNAVAILABLE:
            inventory = None
        issues: dict[int, IssueEvidence] = {}
        duplicates: set[int] = set()
        for entry in inventory.issues if inventory else ():
            if entry.number in issues:
                duplicates.add(entry.number)
            issues[entry.number] = entry
        work = ledger.work if ledger else None
        lead = next(role.account_id for role in identity.roster if role.name == "lead")
        if duplicates:
            for number in duplicates:
                issues[number] = replace(issues[number], conflicted=True)
            provider = Freshness(provider.observed, provider.success, False, provider.state)
        # Stale evidence remains visible but cannot promote an otherwise unsupported stage.
        numbers = issues.keys() | ({work.issue} if work else set())
        board = []
        for number in sorted(numbers):
            saved = work if work and work.issue == number else None
            selected_issue = issues.get(number)
            item = classify(selected_issue, saved, lead=lead, complete=bool(provider.complete))
            if selected_issue is not None and provider.state is Currency.STALE:
                managed = classify(None, saved, lead=lead, complete=False) if saved else None
                if managed and managed.qualification != "insufficient-evidence":
                    item = replace(item, category=managed.category, qualification=managed.qualification)
                else:
                    item = replace(item, category=Category.UNCLASSIFIED, qualification="stale-provider-evidence")
            board.append(item)
        ledger_source = current if ledger else unavailable
        if work and not work.binding_matches:
            ledger_source = replace(ledger_source, state=Currency.STALE)
        return ProjectView(identity, current, activation, activation_time, ledger,
                           ledger_source, provider,
                           len(issues) if inventory else None,
                           inventory is not None and provider.complete is False, tuple(board))

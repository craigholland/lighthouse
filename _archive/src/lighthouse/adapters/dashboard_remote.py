"""Compose explicit GitHub reads and their bounded per-binding display history."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import TypeVar

from lighthouse.adapters.dashboard_selection import DashboardReading
from lighthouse.adapters.github.dashboard_inventory import DashboardGitHub
from lighthouse.adapters.github.transport import Held
from lighthouse.application.dashboard_console import Console, assemble
from lighthouse.application.dashboard_inventory import (
    Inspection,
    IntegrationCurrency,
    InventoryView,
    ResourceList,
)

_Snapshot = TypeVar("_Snapshot", ResourceList, IntegrationCurrency)


def _retain(now: _Snapshot | None, prior: _Snapshot | None) -> _Snapshot | None:
    if now is not None:
        return now
    return replace(prior, stale=True) if prior is not None else None


@dataclass
class _Known:
    fingerprint: str
    inventory: InventoryView = field(default_factory=InventoryView)
    inspections: dict[tuple[str, int], Inspection] = field(default_factory=dict)

    def contains(self, kind: str, number: int) -> bool:
        selected = (self.inventory.issues,) if kind == "issues" else (self.inventory.pulls, self.inventory.merged)
        return any(snapshot is not None and any(item.number == number for item in snapshot.resources)
                   for snapshot in selected)


class DashboardRemote:
    """Reuse current inventory and bounded details, never poll or write a durable cache."""

    def __init__(self, github: DashboardGitHub) -> None:
        self._github = github
        self._known: dict[str, _Known] = {}

    def _binding(self, key: str, reading: DashboardReading) -> _Known | None:
        profile = reading.registration
        if profile is None:
            return None
        prior = self._known.get(key)
        if prior is None or prior.fingerprint != profile.fingerprint:
            prior = self._known[key] = _Known(profile.fingerprint)
        return prior

    def projection(self, key: str, reading: DashboardReading, now: datetime) -> Console:
        bound = self._binding(key, reading)
        return assemble(reading.view, bound.inventory if bound else InventoryView(),
                        tuple(bound.inspections.values()) if bound else (), now)

    def inventory(self, key: str, reading: DashboardReading, clock: Callable[[], datetime]) -> InventoryView:
        profile = reading.registration
        known = self._binding(key, reading)
        if profile is None or known is None:
            return InventoryView(error="configuration-unavailable")
        result = self._github.inventory(profile, reading.github_read_ref, clock, reading.verify_definition)
        previous = known.inventory
        known.inventory = InventoryView(
            _retain(result.issues, previous.issues), _retain(result.pulls, previous.pulls),
            _retain(result.merged, previous.merged), _retain(result.currency, previous.currency), result.error,
        )
        # Re-evaluate exact head on assembly; drop absent resources.
        known.inspections = {target: detail for target, detail in known.inspections.items() if known.contains(*target)}
        return known.inventory

    def inspect(
        self, key: str, reading: DashboardReading, kind: str, number: int, clock: Callable[[], datetime],
    ) -> Inspection:
        profile = reading.registration
        known = self._binding(key, reading)
        if profile is None or known is None or kind not in {"issues", "pulls"} or not known.contains(kind, number):
            raise Held("resource-not-observed")
        ledger = reading.view.ledger
        target = kind, number
        try:
            checked = self._github.inspect(profile, reading.github_read_ref, target, clock,
                                           ledger.work if ledger else None)
        except (OSError, ValueError, TypeError, OverflowError):
            if previous := known.inspections.get(target):
                known.inspections[target] = replace(previous, stale=True)
            raise Held("resource-unavailable") from None
        known.inspections.pop(target, None)
        known.inspections[target] = checked
        if len(known.inspections) > 16:
            del known.inspections[next(iter(known.inspections))]
        return checked

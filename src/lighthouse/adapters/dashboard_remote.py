"""Compose one authorized dashboard GitHub read using known current binding evidence."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from lighthouse.adapters.dashboard_selection import DashboardReading
from lighthouse.adapters.github.dashboard_inventory import DashboardGitHub
from lighthouse.adapters.github.transport import Held
from lighthouse.application.dashboard_inventory import Inspection, InventoryView


@dataclass
class _Known:
    fingerprint: str
    issues: set[int] = field(default_factory=set)
    pulls: set[int] = field(default_factory=set)
    merged: set[int] = field(default_factory=set)


class DashboardRemote:
    """Keep only bounded allowlisted IDs; display retention stays in the browser."""

    def __init__(self, github: DashboardGitHub) -> None:
        self._github = github
        self._known: dict[str, _Known] = {}

    def inventory(self, key: str, reading: DashboardReading, clock: Callable[[], datetime]) -> InventoryView:
        profile = reading.registration
        if profile is None:
            return InventoryView(error="configuration-unavailable")
        known = self._known.get(key)
        if known is None or known.fingerprint != profile.fingerprint:
            known = self._known[key] = _Known(profile.fingerprint)
        result = self._github.inventory(profile, reading.github_read_ref, clock, reading.verify_definition)
        if result.issues is not None:
            known.issues = {item.number for item in result.issues.resources}
        if result.pulls is not None:
            known.pulls = {item.number for item in result.pulls.resources}
        if result.merged is not None:
            known.merged = {item.number for item in result.merged.resources}
        return result

    def inspect(
        self, key: str, reading: DashboardReading, kind: str, number: int, clock: Callable[[], datetime],
    ) -> Inspection:
        profile = reading.registration
        known = self._known.get(key)
        if (profile is None or known is None or known.fingerprint != profile.fingerprint or not (
            (kind == "issues" and number in known.issues)
            or (kind == "pulls" and (number in known.pulls or number in known.merged))
        )):
            raise Held("resource-not-observed")
        ledger = reading.view.ledger
        try:
            return self._github.inspect(profile, reading.github_read_ref, (kind, number), clock,
                                        ledger.work if ledger else None)
        except (OSError, ValueError, TypeError, OverflowError):
            raise Held("resource-unavailable") from None

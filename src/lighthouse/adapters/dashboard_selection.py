"""Compose selected existing local dashboard inputs; never start a listener."""

from __future__ import annotations

import json
import os
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lighthouse.adapters.dashboard_local import (
    LocalConfiguration,
    LocalGit,
    LocalLedger,
)
from lighthouse.application.dashboard import (
    ActivationReceipt,
    DashboardQuery,
    ProjectView,
    Registration,
)

_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_SHA = re.compile(r"[0-9a-f]{40}")
_REF = re.compile(r"LIGHTHOUSE_DASHBOARD_READ_[A-Z0-9_]{1,48}")


def _text(path: Path) -> str:
    if not path.is_absolute() or not path.is_file():
        raise ValueError("Selected dashboard input is unavailable.")
    with path.open("rb") as source:
        data = source.read(32769)
    if len(data) > 32768:
        raise ValueError("Selected dashboard input exceeds its limit.")
    return data.decode("utf-8")


def _table(value: object, required: set[str], optional: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or not required <= value.keys() <= required | optional:
        raise ValueError("Invalid dashboard selection.")
    return value


def _path(value: object) -> Path:
    if not isinstance(value, str) or not value or "\0" in value:
        raise ValueError("Invalid dashboard selection.")
    result = Path(value)
    if not result.is_absolute() or result.drive.startswith("\\\\"):
        raise ValueError("Dashboard paths must be selected absolute local paths.")
    return result


def _recorded_time(raw: object) -> datetime:
    if not isinstance(raw, str):
        raise ValueError("Invalid activation time.")
    value = (datetime.strptime(raw, "%Y-%m-%d %H:%M:%S UTC").replace(tzinfo=UTC)
             if raw.endswith(" UTC") else datetime.fromisoformat(raw))
    if value.utcoffset() is None:
        raise ValueError("Invalid activation time.")
    return value.astimezone(UTC)


def _receipt(path: Path, profile: Registration) -> ActivationReceipt | None:
    """Use the existing optional evidence format; ignore unrelated private fields."""
    try:
        raw = json.loads(_text(path))
        identity = profile.identity
        if (not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1
                or raw.get("repository") != identity.repository or raw.get("state") != "enabled-assisted"
                or raw.get("profile_fingerprint") != profile.fingerprint):
            return None
        definition = raw.get("definition")
        if identity.approved_revision is not None or definition is not None:
            if (not isinstance(definition, dict) or identity.approved_revision is None
                    or definition.get("commit") != identity.approved_revision
                    or definition.get("sha256") != identity.approved_digest):
                return None
        return ActivationReceipt(identity.project, identity.repository, profile.fingerprint,
                                 True, _recorded_time(raw.get("activated_utc")))
    except (OSError, ValueError, OverflowError, RecursionError):
        return None


@dataclass(frozen=True, repr=False)
class SelectedProject:
    """One explicit registration and its independently selected ledger and receipt."""

    key: str
    configuration: LocalConfiguration
    ledger: LocalLedger
    receipt: Path | None
    github_read_ref: str | None = None

    def registration(self) -> Registration:
        """Read only this profile and require the operator-selected identity."""
        registration = self.configuration.registration()
        if registration.identity.project != self.key:
            raise ValueError("Dashboard project identity does not match selection.")
        return registration

    def observe(self, now: datetime) -> DashboardReading:
        """Return a single consistent query result and its private registration identity."""
        try:
            registration = self.registration()
        except Exception:
            registration = None
        receipt = _receipt(self.receipt, registration) if self.receipt and registration else None
        view = DashboardQuery(_Captured(registration, receipt), self.ledger).read(now)
        return DashboardReading(view, registration, self.github_read_ref,
                                lambda sha, remaining: self._currency(registration, sha, remaining))

    def _currency(self, registration: Registration | None, revision: str, remaining: float) -> str:
        if registration is None or self.configuration.git is None:
            return "unknown"
        identity = registration.identity
        if identity.approved_revision is None or identity.approved_digest is None:
            return "unknown"
        return self.configuration.git.currency(identity.repository, identity.approved_revision,
                                               identity.approved_digest, revision, remaining)


@dataclass(frozen=True, repr=False)
class DashboardReading:
    """A private server-side observation; the fingerprint never reaches JSON."""

    view: ProjectView
    registration: Registration | None = None
    github_read_ref: str | None = None
    verify_definition: Callable[[str, float], str] = lambda _sha, _remaining: "unknown"

    @property
    def fingerprint(self) -> str | None:
        return self.registration.fingerprint if self.registration else None


@dataclass(frozen=True, repr=False)
class _Captured:
    project: Registration | None
    receipt: ActivationReceipt | None

    def registration(self) -> Registration:
        if self.project is None:
            raise ValueError("Selected dashboard registration unavailable.")
        return self.project

    def activation(self) -> ActivationReceipt | None:
        return self.receipt


def load_selection(path: Path) -> tuple[SelectedProject, ...]:
    """Validate an explicit bounded packet, without opening profiles or ledgers."""
    raw = _table(tomllib.loads(_text(path)), {"version", "service", "projects"}, set())
    if type(raw["version"]) is not int or raw["version"] != 1:
        raise ValueError("Invalid dashboard settings version.")
    service = _path(raw["service"])
    projects = raw["projects"]
    if not isinstance(projects, list) or not 1 <= len(projects) <= 16:
        raise ValueError("Invalid dashboard project selection.")
    seen: set[str] = set()
    selected = []
    for entry in projects:
        item = _table(entry, {"id", "profile", "ledger"}, {"activation", "git", "github_read_ref"})
        key = item["id"]
        if not isinstance(key, str) or not _ID.fullmatch(key) or key in seen:
            raise ValueError("Invalid dashboard project ID.")
        seen.add(key)
        configuration = LocalConfiguration(service, _path(item["profile"]))
        if "git" in item:
            git = _table(item["git"], {"executable", "workspace", "base"}, set())
            if not isinstance(git["base"], str) or not _SHA.fullmatch(git["base"]):
                raise ValueError("Invalid dashboard definition base.")
            environment = tuple((name, os.environ[name]) for name in ("SystemRoot", "TEMP", "WINDIR", "TMP")
                                if name in os.environ)
            configuration = replace(configuration, git=LocalGit(
                _path(git["executable"]), _path(git["workspace"]), environment, git["base"],
            ))
        reference = item.get("github_read_ref")
        if "github_read_ref" in item and (not isinstance(reference, str) or not _REF.fullmatch(reference)):
            raise ValueError("Invalid dashboard read capability reference.")
        selected.append(SelectedProject(key, configuration, LocalLedger(_path(item["ledger"])),
                                        _path(item["activation"]) if "activation" in item else None, reference))
    return tuple(selected)

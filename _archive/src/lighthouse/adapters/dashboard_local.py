"""Selected local reads for the dashboard: configuration and existing ledger only."""

import re
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from lighthouse.adapters.git_definition import approved_definition
from lighthouse.adapters.local_git import evidence_git
from lighthouse.adapters.sqlite.ledger import SQLiteLedger
from lighthouse.application.dashboard import (
    ActivationReceipt,
    LedgerEvidence,
    ProjectIdentity,
    Registration,
    Role,
)
from lighthouse.application.dashboard_board import RecordedWork
from lighthouse.application.ledger import LedgerError
from lighthouse.configuration import (
    ConfigurationError,
    DefinitionPin,
    LocalBinding,
    load_configuration,
    profile_fingerprint,
)
from lighthouse.domain.workflow import Outcome
from lighthouse.operator_status import status_fields

_ENV = {"SystemRoot", "WINDIR", "TEMP", "TMP", "PATH"}


@dataclass(frozen=True, repr=False)
class LocalGit:
    """Explicit existing checkout, pinned executable, environment, and base; never fetch."""

    executable: Path
    workspace: Path
    environment: tuple[tuple[str, str], ...]
    selected_base: str

    def definition(self, binding: LocalBinding) -> bytes:
        env = dict(self.environment)
        if (not self.executable.is_absolute() or self.executable.name.lower() != "git.exe"
                or not self.workspace.is_absolute()
                or any(path.drive.startswith("\\\\") for path in (self.executable, self.workspace))
                or self.workspace.resolve(strict=True) != Path(binding.review_workspace).resolve(strict=True)
                or not {"SystemRoot", "TEMP"} <= env.keys() <= _ENV or len(env) != len(self.environment)
                or any(not value or "\0" in value for value in env.values())):
            raise ConfigurationError("Dashboard Git selection unavailable.")
        return self._at_revision(binding.repository, binding.definition, self.selected_base)

    def _at_revision(self, repository: str, pin: DefinitionPin, revision: str, budget: float = 8) -> bytes:
        deadline = monotonic() + min(budget, 8)
        env = dict(self.environment)
        return approved_definition(
            lambda *args: evidence_git(self.executable, self.workspace, env, deadline, *args),
            repository=repository, workspace=self.workspace, pin=pin, base=revision,
        )


    def currency(self, repository: str, commit: str, digest: str, revision: str, budget: float) -> str:
        """Compare a provider branch SHA with the existing approved local one; never fetch."""
        try:
            self._at_revision(repository, DefinitionPin(commit, digest), revision, budget)
            return "matches-approved-definition"
        except ConfigurationError as error:
            if str(error) == "Selected base definition requires a new approved pin.":
                return "needs-pin-refresh"
            return "unknown"
        except (ValueError, OSError):
            return "unknown"


@dataclass(frozen=True, repr=False)
class LocalConfiguration:
    """Resolve only explicitly selected existing files, with optional normalized receipt."""

    service: Path
    profile: Path
    git: LocalGit | None = None
    receipt: ActivationReceipt | None = None

    def registration(self) -> Registration:
        """Expose only intentionally public configuration facts."""
        if not self.service.is_absolute() or not self.profile.is_absolute():
            raise ConfigurationError("Dashboard configuration selection unavailable.")
        config = load_configuration(self.service, (self.profile,), definition=self.git.definition if self.git else None)
        profile, = config.projects
        identity = ProjectIdentity(
            profile.project, profile.repository, profile.integration, profile.release,
            (Role("owner", profile.actors.owner), Role("lead", profile.actors.lead),
             Role("implementer", profile.actors.implementer)),
            profile.definition.commit if profile.definition else None,
            profile.definition.sha256 if profile.definition else None,
            self.git.selected_base if profile.definition and self.git else None,
        )
        return Registration(identity, profile_fingerprint(config.service, profile), profile.labels.blocked)

    def activation(self) -> ActivationReceipt | None:
        """Return optional recorded evidence, not schema defaults or live authority."""
        return self.receipt


@dataclass(frozen=True, repr=False)
class LocalLedger:
    """Read one existing selected ledger; never create, migrate, reconcile or reserve."""

    path: Path

    def snapshot(self, project: Registration) -> LedgerEvidence:
        """Summarize current recorded work and normalized hold evidence."""
        if not self.path.is_absolute():
            raise LedgerError("Dashboard ledger selection unavailable.")
        with self.path.open("rb") as stream:
            header = stream.read(20)
        # This ledger uses rollback journaling. Refuse WAL, which can require writing sidecars.
        if len(header) != 20 or header[:16] != b"SQLite format 3\0" or header[18:20] != b"\x01\x01":
            raise LedgerError("Dashboard ledger unavailable.")
        view = SQLiteLedger(self.path, read_only=True).operator_snapshot(
            project.identity.repository, None, reject_unrelated=True,
        )
        status = status_fields(view)
        work = view.state.work
        head = status.get("head")
        owner_hold = status.get("dispatch_next_actor") == "owner" or (
            view.state.outcome is Outcome.HOLD and status.get("next_actor") == project.identity.roster[0].account_id
        )
        recorded = RecordedWork(
            work.issue, view.state.outcome, work.pr,
            head if isinstance(head, str) and re.fullmatch("[0-9a-f]{40}", head) else None,
            owner_hold, work.binding.profile == project.fingerprint,
        ) if work else None

        def field(name: str) -> str | None:
            value = status.get(name)
            return value if isinstance(value, str) else None

        return LedgerEvidence(
            view.state.outcome, field("status"),
            owner_hold,
            recorded, field("local_cleanup"), field("remote"),
        )

"""Use only owned Git and SQLite fixtures through the real query composition."""

import os
import shutil
import sqlite3
import subprocess
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from test_dashboard import NOW, config
from test_ledger import claim

from lighthouse.adapters.dashboard_local import LocalGit, LocalLedger
from lighthouse.adapters.sqlite.ledger import SQLiteLedger
from lighthouse.application.dashboard import Currency, DashboardQuery
from lighthouse.application.ledger import WriteResult
from lighthouse.domain.workflow import Outcome


def test_sqlite_idle_unrelated_corrupt_and_no_creation(tmp_path: Path) -> None:
    path = tmp_path / "ledger"
    query = DashboardQuery(config(), LocalLedger(path))
    assert query.read(NOW).ledger is None and not path.exists()
    ledger = SQLiteLedger.initialize(path)
    before = path.read_bytes()
    view = query.read(NOW)
    assert view.ledger and view.ledger.phase is Outcome.IDLE
    assert path.read_bytes() == before and tuple(tmp_path.iterdir()) == (path,)
    assert ledger.record(claim("example-org/beta")) is WriteResult.COMMITTED
    before = path.read_bytes()
    assert query.read(NOW).ledger_source.state is Currency.UNAVAILABLE
    assert path.read_bytes() == before and tuple(tmp_path.iterdir()) == (path,)
    assert ledger.record(claim("example-org/alpha", order="another")) is WriteResult.COMMITTED
    before = path.read_bytes()
    view = query.read(NOW)
    assert view.ledger and view.ledger.phase is Outcome.IMPLEMENT
    assert view.ledger.work and view.ledger.work.issue > 0
    assert path.read_bytes() == before and tuple(tmp_path.iterdir()) == (path,)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA journal_mode=WAL").fetchone()
    before = path.read_bytes()
    assert query.read(NOW).ledger is None
    assert path.read_bytes() == before and tuple(tmp_path.iterdir()) == (path,)
    path.write_bytes(b"malformed-private-fixture")
    assert query.read(NOW).ledger is None


def test_real_pinned_blob_without_review_runtime(tmp_path: Path) -> None:
    executable = shutil.which("git.exe")
    assert executable is not None, "Windows Git fixture requires installed git.exe"
    git = Path(executable)
    workspace = tmp_path / "private-review-workspace"
    workspace.mkdir()
    environment = tuple((key, os.environ[key]) for key in ("SystemRoot", "TEMP"))

    def run(*args: str) -> str:
        return subprocess.run(
            [str(git), "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", "-c", "user.name=Fixture",
             "-c", "user.email=fixture@example.invalid", "-c", "core.hooksPath=NUL", *args],
            cwd=workspace, env=dict(environment) | {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "NUL"},
            capture_output=True, check=True, timeout=8,
        ).stdout.decode("ascii").strip()

    run("init")
    run("remote", "add", "origin", "https://github.com/example-org/alpha.git")
    blob = workspace / ".lighthouse/project.toml"
    blob.parent.mkdir()
    original = b"""version = 1
project = "alpha"
repository = "example-org/alpha"
adapter = "github"
[actors]
owner = 101
lead = 102
implementer = 103
[verification]
directory = "."
commands = ["private-command-sentinel"]
"""
    blob.write_bytes(original)
    run("add", ".lighthouse/project.toml")
    run("commit", "-m", "Approved fixture")
    pin = run("rev-parse", "HEAD")
    run("commit", "--allow-empty", "-m", "Unchanged descendant")
    same = run("rev-parse", "HEAD")
    input_file = tmp_path / "private-binding.toml"
    binding = f"""version = 2
project = "alpha"
repository = "example-org/alpha"
credential_ref = "ref:private-alias-sentinel"
[workspaces]
implementation = "{(tmp_path / 'private-implementation').as_posix()}"
review = "{workspace.as_posix()}"
[definition]
commit = "{pin}"
sha256 = "{sha256(original).hexdigest()}"
"""
    input_file.write_text(binding, encoding="utf-8")
    source = replace(config(), profile=input_file, git=LocalGit(git, workspace, environment, same))
    local = LocalLedger(tmp_path / "nonexistent")
    blob.write_bytes(original.replace(b"lead = 102", b"lead = 196"))
    view = DashboardQuery(source, local).read(NOW)
    assert view.project and view.project.roster[1].account_id == 102
    assert (view.project.approved_revision, view.project.selected_base) == (pin, same)
    assert all(marker not in repr(view) for marker in ("private-", str(tmp_path)))
    run("add", ".lighthouse/project.toml")
    run("commit", "-m", "Changed definition")
    changed = run("rev-parse", "HEAD")
    assert source.git
    for selected in ("missing", changed):
        bad = replace(source, git=replace(source.git, selected_base=selected))
        assert DashboardQuery(bad, local).read(NOW).project is None
    input_file.write_text(binding.replace(sha256(original).hexdigest(), "9" * 64), encoding="utf-8")
    assert DashboardQuery(source, local).read(NOW).project is None


def test_interrupted_claim_preserves_uncertainty_and_lifecycle(tmp_path: Path) -> None:
    from test_coordinator import accept
    from test_github import REPO
    from test_t07_dispatch import commit_review

    from lighthouse.application.dashboard_board import Category
    from lighthouse.application.review_dispatch import Attempt

    path = tmp_path / "ledger"
    ledger = SQLiteLedger.initialize(path)
    accept(tmp_path, ledger)
    request = commit_review(tmp_path, ledger)
    assert ledger.claim_review(Attempt(request.target, "a" * 64))
    profile = tmp_path / "project.toml"
    profile.write_text(
        config().profile.read_text(encoding="utf-8").replace("example-org/alpha", REPO), encoding="utf-8",
    )
    before = path.read_bytes()
    result = DashboardQuery(replace(config(), profile=profile), LocalLedger(path)).read(NOW)
    assert result.ledger and result.ledger.status == "execution-unknown" and result.ledger.owner_hold
    assert result.board[0].category is Category.AWAITING_OWNER
    assert result.board[0].qualification == "recorded-owner-hold"
    assert path.read_bytes() == before
    assert ledger.review_attempt(REPO, request.target.dispatch) is not None
    assert request.target.dispatch not in repr(result)

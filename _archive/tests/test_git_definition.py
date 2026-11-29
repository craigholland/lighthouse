"""Test the existing read-only Git boundary against owned synthetic commits."""

import os
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
from time import monotonic

import pytest

from lighthouse.adapters.codex.windows_session import (
    PrivateWindowsReview,
    WindowsReviewOwner,
)
from lighthouse.adapters.git_definition import DEFINITION_PATH, approved_definition
from lighthouse.configuration import ConfigurationError, DefinitionPin

PORTABLE = b'version = 1'
ORIGIN = "https://github.com/example-org/definition"


def test_approved_definition_is_bound_to_exact_git_commits_and_files(tmp_path: Path) -> None:
    checkout = tmp_path / "review"
    checkout.mkdir()
    git = shutil.which("git")
    assert git is not None
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

    def setup(*args: str) -> str:
        return subprocess.run([git, *args], cwd=checkout, env=env, check=True, capture_output=True,
                              timeout=5).stdout.decode().strip()

    setup("init", "-b", "main")
    setup("config", "remote.origin.url", ORIGIN)
    setup("config", "user.name", "Synthetic fixture")
    setup("config", "user.email", "fixture@example.invalid")
    file = checkout / DEFINITION_PATH

    def commit(name: str, *, empty: bool = False) -> str:
        setup("commit", *(("--allow-empty",) if empty else ()), "-m", name)
        return setup("rev-parse", "HEAD")

    first = commit("missing", empty=True)
    file.parent.mkdir()
    file.write_bytes(PORTABLE)
    setup("add", "--", DEFINITION_PATH)
    approved = commit("definition")
    base = commit("later base", empty=True)
    file.write_bytes(b"proposed alternate configuration")
    setup("add", "--", DEFINITION_PATH)
    proposed = commit("proposed definition")
    file.write_bytes(b"dirty worktree is not authority")

    owner = WindowsReviewOwner(PrivateWindowsReview(
        "example-org/definition", checkout, tmp_path / "inert.exe", "a" * 64,
        Path(git), tmp_path / "unused-home", (("SystemRoot", os.environ["SystemRoot"]), ("TEMP", str(tmp_path))),
    ))

    def read(pin: str, selected: str, data: bytes = PORTABLE, *, repo: str = "example-org/definition") -> bytes:
        cutoff = monotonic() + 8
        return approved_definition(lambda *args: owner.evidence_git(cutoff, *args), repository=repo,
                                   workspace=checkout, pin=DefinitionPin(pin, sha256(data).hexdigest()),
                                   base=selected)

    assert read(approved, base) == PORTABLE
    assert read(approved, approved) == PORTABLE
    with pytest.raises(ConfigurationError, match="new approved pin"):
        read(approved, proposed)
    with pytest.raises(ConfigurationError, match="ancestor"):
        read(proposed, base, b"proposed alternate configuration")
    with pytest.raises(ConfigurationError, match="tracked regular"):
        read(first, first)
    with pytest.raises(ConfigurationError, match="identity"):
        read(approved, base, repo="other-org/definition")
    with pytest.raises(ConfigurationError, match="digest"):
        read(approved, base, b"wrong")

    for name, data, reason in (
        ("too large", b"x" * 65537, "size"),
        ("binary", b"x\0y", "valid text"),
    ):
        file.write_bytes(data)
        setup("add", "--", DEFINITION_PATH)
        revision = commit(name)
        with pytest.raises(ConfigurationError, match=reason):
            read(revision, revision, data)
    oid = setup("hash-object", "-w", "--", DEFINITION_PATH)
    setup("update-index", "--cacheinfo", f"120000,{oid},{DEFINITION_PATH}")
    link = commit("symlink metadata")
    with pytest.raises(ConfigurationError, match="tracked regular"):
        read(link, link)

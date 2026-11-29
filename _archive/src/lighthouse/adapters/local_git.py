"""Bounded local Git reads shared by evidence consumers."""
import subprocess
from pathlib import Path
from time import monotonic


def evidence_git(git: Path, workspace: Path, environment: dict[str, str],
                 deadline: float, *args: str) -> bytes:
    """Run fixed caller-owned queries with no ambient Git settings or lazy fetch."""
    left = deadline - monotonic()
    if left <= 0:
        raise TimeoutError
    quiet = "--quiet" in args
    try:
        result = subprocess.run(
            [str(git), "--no-optional-locks", "--no-replace-objects",
             "-c", "core.fsmonitor=false", *args], cwd=workspace, capture_output=True,
            check=False, timeout=min(left, 2),
            env=environment | {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "NUL", "GIT_NO_LAZY_FETCH": "1"},
            creationflags=0x08000000,
        )
    except subprocess.SubprocessError:
        raise OSError("snapshot Git unavailable") from None
    if len(result.stdout) > 220_000 or monotonic() >= deadline:
        raise OSError("snapshot output budget")
    if quiet and result.returncode in (0, 1) and not result.stdout and not result.stderr:
        return str(result.returncode).encode()
    if result.returncode != 0 or quiet or result.stderr:
        raise OSError("snapshot Git unavailable")
    return result.stdout

"""Fixed check execution for the two opt-in trusted local work adapters."""

import asyncio
from contextlib import suppress
from dataclasses import dataclass
import json
from math import isfinite
import os
from pathlib import Path
import subprocess

from src.backend.domain.errors import messages as errors
from src.backend.infrastructure.adapters.node_proof import read_configuration_file


_OUTPUT_LIMIT = 8192
_CHECK_ENV = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")


@dataclass(frozen=True, slots=True)
class WorkConfiguration:
    """Store only the fixed operator-supplied check invocation."""

    argv: tuple[str, ...]
    timeout_seconds: float


def read_work_configuration(path: Path, workspace: Path) -> WorkConfiguration:
    """Read a small private operator file outside the writable checkout."""
    try:
        if path.resolve(strict=True).is_relative_to(workspace):
            raise ValueError
        data = json.loads(read_configuration_file(str(path), 8192))
        if not isinstance(data, dict) or set(data) != {"check_argv", "check_timeout_seconds"}:
            raise ValueError
        argv, seconds = data["check_argv"], data["check_timeout_seconds"]
        if (not isinstance(argv, list) or not argv
                or not all(isinstance(arg, str) and "\0" not in arg for arg in argv)
                or type(seconds) not in (int, float) or not isfinite(seconds) or seconds <= 0):
            raise ValueError
        exe = Path(argv[0])
        if (not exe.is_absolute() or not exe.is_file()
                or (os.name == "nt" and exe.suffix.lower() != ".exe")):
            raise ValueError
        return WorkConfiguration(tuple(argv), seconds)
    except (OSError, RuntimeError, ValueError, OverflowError):
        raise ValueError(errors.WORK_CONFIG_INVALID) from None


async def _check_output(process: asyncio.subprocess.Process) -> str:
    """Drain the pipe without retaining unbounded child output."""
    output = bytearray()
    while chunk := await process.stdout.read(4096):
        output.extend(chunk[:max(0, _OUTPUT_LIMIT - len(output))])
    await process.wait()
    return output.decode("utf-8", "replace")


async def run_workspace_check(workspace: Path, config: WorkConfiguration):
    """Run fixed argv without shell or inherited provider/Node credentials."""
    env = {key: os.environ[key] for key in _CHECK_ENV if key in os.environ}
    process = await asyncio.create_subprocess_exec(
        *config.argv, cwd=workspace, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    try:
        async with asyncio.timeout(config.timeout_seconds):
            output = await _check_output(process)
        return {"exit_code": process.returncode, "output": output}
    except (OSError, TimeoutError, asyncio.CancelledError):
        try:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
            # Direct exit alone does not close output inherited by a descendant.
            async with asyncio.timeout(3):
                await _check_output(process)
        except (OSError, TimeoutError, asyncio.CancelledError):
            raise RuntimeError(errors.WORK_CHECK_UNSETTLED) from None
        raise

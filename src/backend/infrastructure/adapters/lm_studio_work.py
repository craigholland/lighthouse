"""The opt-in host work functions for LM Studio, separate from Node tools."""

import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile
from dataclasses import dataclass

from src.backend.domain.errors import messages
from src.backend.domain.errors.messaging import ContextUnavailable
from src.backend.infrastructure.adapters.workspace_check import WorkConfiguration, run_workspace_check


_FILE_LIMIT = 16 * 1024
WORK_NAMES = frozenset(("work_read", "work_edit", "work_check"))


def functions() -> list[dict]:
    """Advertise only bounded local work operations in the Responses function format."""
    return [
        {"type": "function", "name": name, "description": description, "strict": False,
         "parameters": {"type": "object", "properties": {key: {"type": "string"} for key in required},
                        "required": required, "additionalProperties": False}}
        for name, description, required in (
            ("work_read", "Read an existing UTF-8 text file by workspace-relative path.", ["path"]),
            ("work_edit", "Replace exactly one occurrence of old_text in an existing workspace file.",
             ["path", "old_text", "new_text"]),
            ("work_check", "Run the fixed operator-configured workspace check. No arguments.", []),
        )
    ]


def _file(workspace: Path, raw: object) -> tuple[Path, str]:
    """Resolve a relative path to a bounded regular text file inside the selected workspace."""
    if not isinstance(raw, str) or not raw or len(raw) > 1024:
        raise ValueError
    relative = Path(raw)
    if relative.anchor or ".." in relative.parts or (os.name == "nt" and ":" in raw):
        raise ValueError
    path = (workspace / relative).resolve(strict=True)
    if not path.is_relative_to(workspace) or not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        raw_bytes = stream.read(_FILE_LIMIT + 1)
    if len(raw_bytes) > _FILE_LIMIT or b"\0" in raw_bytes:
        raise ValueError
    return path, raw_bytes.decode("utf-8")


def _edit(path: Path, current: str, old: object, new: object) -> None:
    """Replace one exact occurrence without writing a partially updated source file."""
    if not isinstance(old, str) or not isinstance(new, str) or not old or old == new:
        raise ValueError
    index = current.find(old)
    if index < 0 or current.find(old, index + 1) != -1:
        raise ValueError
    updated = (current[:index] + new + current[index + len(old):]).encode("utf-8")
    if len(updated) > _FILE_LIMIT or b"\0" in updated:
        raise ValueError
    pending = None
    try:
        with NamedTemporaryFile(prefix=".lighthouse-edit-", dir=path.parent, delete=False) as stream:
            pending = Path(stream.name)
            stream.write(updated)
        pending.chmod(stat.S_IMODE(path.stat().st_mode))
        # The work scope is trusted-local, not a filesystem sandbox for hostile writers.
        os.replace(pending, path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


@dataclass(frozen=True, slots=True)
class LMWork:
    """One explicitly configured workspace and its fixed verification command."""

    workspace: Path
    check: WorkConfiguration

    async def execute(self, name: str, arguments: dict) -> str:
        """Dispatch a model-selected operation without granting shell or Node authority."""
        expected = {"work_read": {"path"}, "work_edit": {"path", "old_text", "new_text"}, "work_check": set()}
        if name not in expected or set(arguments) != expected[name]:
            return json.dumps({"error": messages.LM_WORK_ARGUMENTS})
        if name == "work_check":
            try:
                result = await run_workspace_check(self.workspace, self.check)
            except TimeoutError:
                result = {"error": messages.WORK_CHECK_TIMED_OUT}
            except OSError:
                result = {"error": messages.WORK_CHECK_UNAVAILABLE}
            except RuntimeError as error:
                raise ContextUnavailable(messages.WORK_CHECK_UNSETTLED) from error
        else:
            try:
                path, content = _file(self.workspace, arguments["path"])
            except (OSError, RuntimeError, ValueError):
                return json.dumps({"error": messages.LM_WORK_PATH})
            if name == "work_read":
                result = {"content": content}
            else:
                try:
                    _edit(path, content, arguments["old_text"], arguments["new_text"])
                except ValueError:
                    return json.dumps({"error": messages.LM_WORK_EDIT_INVALID})
                except OSError as error:
                    raise ContextUnavailable(messages.LM_WORK_EDIT_UNCERTAIN) from error
                result = {"changed": True}
        return json.dumps(result)

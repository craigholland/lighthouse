"""Fixed read-only repository definition selection over the local Git boundary."""

import re
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path

from lighthouse.configuration import (
    MAX_CONFIGURATION_BYTES,
    ConfigurationError,
    DefinitionPin,
)

DEFINITION_PATH = ".lighthouse/project.toml"
_REVISION = re.compile(r"[a-f0-9]{40}")
_ENTRY = re.compile(rb"100(?:644|755) blob ([a-f0-9]{40})\t\.lighthouse/project\.toml\0")


def _blob(git: Callable[..., bytes], revision: str) -> bytes:
    if git("rev-parse", "--verify", revision + "^{commit}").strip() != revision.encode("ascii"):
        raise ConfigurationError("Definition revision is not an exact commit.")
    entry = _ENTRY.fullmatch(git("ls-tree", "-z", revision, "--", DEFINITION_PATH))
    if entry is None:
        raise ConfigurationError("Approved definition is not a tracked regular file.")
    oid = entry[1].decode("ascii")
    count = git("cat-file", "-s", oid).strip()
    if not count.isdigit() or len(count) > 5 or not 0 < (size := int(count)) <= MAX_CONFIGURATION_BYTES:
        raise ConfigurationError("Approved definition size is invalid.")
    value = git("cat-file", "blob", oid)
    if len(value) != size or b"\0" in value:
        raise ConfigurationError("Approved definition is not valid text.")
    return value


def approved_definition(
    git: Callable[..., bytes], *, repository: str, workspace: Path, pin: DefinitionPin, base: str,
) -> bytes:
    """Read exact pinned bytes and require unchanged policy at the selected base."""
    if not _REVISION.fullmatch(pin.commit) or not _REVISION.fullmatch(base):
        raise ConfigurationError("Invalid definition revisions.")
    # Path and remote identify the checkout independently of the blob contents.
    origin = f"https://github.com/{repository}"
    root = Path(git("rev-parse", "--show-toplevel").decode("utf-8").rstrip("\r\n"))
    if (not root.is_absolute() or root.resolve(strict=True) != workspace.resolve(strict=True)
            or git("config", "--local", "--get-all", "remote.origin.url").decode("utf-8").splitlines()
            not in ([origin], [origin + ".git"])):
        raise ConfigurationError("Definition checkout identity could not be verified.")
    content = _blob(git, pin.commit)
    if sha256(content).hexdigest() != pin.sha256:
        raise ConfigurationError("Approved definition digest changed.")
    if base != pin.commit:
        if git("merge-base", "--all", pin.commit, base).strip() != pin.commit.encode("ascii"):
            raise ConfigurationError("Definition pin is not an ancestor of the selected base.")
        if sha256(_blob(git, base)).hexdigest() != pin.sha256:
            raise ConfigurationError("Selected base definition requires a new approved pin.")
    return content

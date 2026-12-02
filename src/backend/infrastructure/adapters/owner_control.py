"""Read the ready-only view of the protected external Owner control file."""

import json
import os
import re
import stat
from pathlib import Path
from uuid import UUID

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.owner_security import DatabaseIdentity, ReadyOwnerControl

_MAX_BYTES = 8_192
_FIELDS = frozenset({
    "version", "installation_uid", "owner_uid", "authority_epoch",
    "initialized", "recovery_code_uid", "recovery_code_verifier",
    "database", "mode", "pending_operation_uid", "pending_authority_epoch",
})
_DB_FIELDS = frozenset({"system_identifier", "database_oid"})


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Parse one object without silently overwriting duplicate keys."""
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate control key.")
        result[key] = value
    return result


def _uuid(value: object) -> UUID:
    """Require a nonzero UUID in canonical form."""
    if not isinstance(value, str):
        raise ValueError("Malformed control UUID.")
    parsed = UUID(value)
    if parsed.int == 0 or str(parsed) != value:
        raise ValueError("Malformed control UUID.")
    return parsed


def _uint(value: object, limit: int) -> int:
    """Reject booleans, nonintegers and out-of-range values."""
    if not isinstance(value, int) or isinstance(value, bool) or not 0 < value <= limit:
        raise ValueError("Malformed control integer.")
    return value


def _decode_ready(data: bytes) -> ReadyOwnerControl:
    """Require the complete version-one ready envelope, returning no verifier."""
    value = json.loads(data.decode("utf-8"), object_pairs_hook=_object)
    if (
        not isinstance(value, dict) or value.keys() != _FIELDS
        or _uint(value["version"], 1) != 1
        or value["mode"] != "ready" or value["initialized"] is not True
        or value["pending_operation_uid"] is not None
        or value["pending_authority_epoch"] is not None
    ):
        raise ValueError("Control record is not a supported ready record.")
    _uuid(value["recovery_code_uid"])
    verifier = value["recovery_code_verifier"]
    if not isinstance(verifier, str) or re.fullmatch(r"[0-9a-f]{64}", verifier) is None:
        raise ValueError("Malformed control verifier.")
    database = value["database"]
    if not isinstance(database, dict) or database.keys() != _DB_FIELDS:
        raise ValueError("Malformed control database identity.")
    return ReadyOwnerControl(
        installation_uid=_uuid(value["installation_uid"]),
        owner_uid=_uuid(value["owner_uid"]),
        authority_epoch=_uint(value["authority_epoch"], 2**63 - 1),
        database=DatabaseIdentity(
            system_identifier=_uint(database["system_identifier"], 2**64 - 1),
            database_oid=_uint(database["database_oid"], 2**32 - 1),
        ),
    )


class ProtectedOwnerControlFile:
    """Read an explicit, operator-configured file through a protected directory."""

    def __init__(self, path: Path) -> None:
        """Accept a trusted absolute control path rather than caller input."""
        if not path.is_absolute():
            raise ValueError("Owner control path must be absolute.")
        self._path = path

    def read_ready(self) -> ReadyOwnerControl:
        """Validate a new bounded snapshot, or fail closed with a fixed error.

        The deployment must enforce protected parent ACLs and a read-only
        directory mount. This reader does not provision or verify those ACLs.
        Opening anew allows an operator's atomic replacement to become visible.
        """
        try:
            flags = (
                os.O_RDONLY | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
            )
            with open(self._path, "rb", opener=lambda path, _: os.open(path, flags)) as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ValueError("Control record is not a regular file.")
                data = stream.read(_MAX_BYTES + 1)
            if len(data) > _MAX_BYTES:
                raise ValueError("Control record exceeds bound.")
            return _decode_ready(data)
        except (OSError, ValueError, RecursionError):
            raise OwnerRecoveryRequiredError() from None

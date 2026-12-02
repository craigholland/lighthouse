"""Read bounded, fail-closed views of the private external Owner control file."""

import json
import os
import re
import stat
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.owner_security import (
    DatabaseIdentity, OperatorCapability, ProtectedOwnerState, ReadyOwnerControl, SecurityMode,
)

_MAX_BYTES = 8_192
_FIELDS = frozenset({
    "version", "installation_uid", "owner_uid", "authority_epoch",
    "initialized", "recovery_code_uid", "recovery_code_verifier",
    "database", "mode", "pending_operation_uid", "pending_authority_epoch",
})
_DB_FIELDS = frozenset({"system_identifier", "database_oid"})
_PENDING = frozenset({
    SecurityMode.BOOTSTRAP_PENDING, SecurityMode.SECURITY_PENDING, SecurityMode.RECOVERY_PENDING,
})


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


def _digest(value: object) -> bytes:
    """Read only canonical fixed-length SHA256 verifier encodings."""
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("Malformed control verifier.")
    return bytes.fromhex(value)


def _capability(value: object) -> OperatorCapability:
    """Decode a fixed UTC expiry and the scoped proof-of-possession digest."""
    if not isinstance(value, dict) or value.keys() != {"verifier", "expires_at"}:
        raise ValueError("Malformed operator capability.")
    timestamp = value["expires_at"]
    if not isinstance(timestamp, str) or re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", timestamp,
    ) is None:
        raise ValueError("Malformed operator expiry.")
    expiry = datetime.fromisoformat(timestamp)
    if expiry.tzinfo is not UTC:
        raise ValueError("Malformed operator expiry.")
    return OperatorCapability(_digest(value["verifier"]), expiry)


def decode_protected_owner_state(data: bytes) -> ProtectedOwnerState:
    """Validate exact mode-specific shapes with no permissive missing-state default."""
    if len(data) > _MAX_BYTES:
        raise ValueError("Control record exceeds bound.")
    value = json.loads(data.decode("utf-8"), object_pairs_hook=_object)
    if not isinstance(value, dict) or _uint(value.get("version"), 1) != 1:
        raise ValueError("Unsupported Owner control record.")
    mode = SecurityMode(value.get("mode"))
    pending = mode in _PENDING
    required = _FIELDS | {"capability"} if pending else _FIELDS
    restored = "restore_intent_uid" in value
    if value.keys() != (required | {"restore_intent_uid"} if restored else required):
        raise ValueError("Invalid Owner control fields.")
    if mode is SecurityMode.UNINITIALIZED or restored and mode not in (
        SecurityMode.RECOVERY_REQUIRED,SecurityMode.RECOVERY_PENDING,
    ):
        raise ValueError("Uninitialized authority cannot be used.")
    epoch = _uint(value["authority_epoch"], 2**63 - 1)
    bootstrap = mode is SecurityMode.BOOTSTRAP_PENDING
    if value["initialized"] is not (not bootstrap):
        raise ValueError("Invalid Owner initialization flag.")
    recovery_uid = value["recovery_code_uid"]
    recovery_verifier = value["recovery_code_verifier"]
    if bootstrap:
        if recovery_uid is not None or recovery_verifier is not None or epoch != 1:
            raise ValueError("Bootstrap cannot override existing recovery authority.")
    else:
        recovery_uid = _uuid(recovery_uid)
        recovery_verifier = _digest(recovery_verifier)
    operation = value["pending_operation_uid"]
    pending_epoch = value["pending_authority_epoch"]
    if pending:
        operation = _uuid(operation)
        pending_epoch = _uint(pending_epoch, 2**63 - 1)
        if pending_epoch != epoch + int(not bootstrap):
            raise ValueError("Invalid next Owner epoch.")
    elif operation is not None or pending_epoch is not None:
        raise ValueError("Non-pending state contains pending operation authority.")
    database = value["database"]
    if not isinstance(database, dict) or database.keys() != _DB_FIELDS:
        raise ValueError("Malformed control database identity.")
    return ProtectedOwnerState(
        _uuid(value["installation_uid"]), _uuid(value["owner_uid"]), epoch,
        DatabaseIdentity(
            _uint(database["system_identifier"], 2**64 - 1),
            _uint(database["database_oid"], 2**32 - 1),
        ),
        mode, recovery_uid, recovery_verifier, operation, pending_epoch,
        _capability(value["capability"]) if pending else None,
        _uuid(value["restore_intent_uid"]) if restored else None,
    )


class ProtectedOwnerControlFile:
    """Read an explicit, operator-configured file through a protected directory."""

    def __init__(self, path: Path) -> None:
        """Accept a trusted absolute control path rather than caller input."""
        if not path.is_absolute():
            raise ValueError("Owner control path must be absolute.")
        self._path = path

    def read_ready(self) -> ReadyOwnerControl:
        """Read ordinary authorization state without returning any verifier."""
        state = self.read_protected()
        if state.mode is not SecurityMode.READY:
            raise OwnerRecoveryRequiredError()
        return ReadyOwnerControl(
            state.installation_uid, state.owner_uid, state.authority_epoch, state.database,
        )

    def read_protected(self) -> ProtectedOwnerState:
        """Read a fresh private snapshot from the operator-owned read-only directory."""
        try:
            flags = (
                os.O_RDONLY | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
            )
            with open(self._path, "rb", opener=lambda path, _: os.open(path, flags)) as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ValueError("Control record is not a regular file.")
                data = stream.read(_MAX_BYTES + 1)
            return decode_protected_owner_state(data)
        except (OSError, ValueError, RecursionError):
            raise OwnerRecoveryRequiredError() from None

"""Share finite Pass 3 administrative paths and native request limits."""

import re

from src.backend.services.api.registry_routes import UID

_IMPORT = re.compile(rf"/api/machines/{UID}/certificates")
_ACTIONS = re.compile(
    rf"/api/(?:runtimes/{UID}/enrollment-authorizations|enrollment-authorizations/{UID}/revoke|"
    rf"machines/{UID}/certificates|machine-certificates/{UID}/(?:activate|revoke|revocation-confirmations)|runtime-authentication-keys/{UID}/revoke|"
    rf"runtime-authentication-operations/{UID}/authorize-replacement|"
    rf"runtimes/{UID}/(?:integration|participation-mode|key-transitions)|runtime-key-transitions/{UID}/(?:activate|cancel))"
)


def runtime_owner_write(path: str) -> bool:
    """Recognize only individually implemented typed Runtime administration actions."""
    return _ACTIONS.fullmatch(path) is not None


def owner_body_limit(path: str) -> int:
    """Keep the old body bound except on exact public certificate import."""
    return 32768 if _IMPORT.fullmatch(path) else 4096

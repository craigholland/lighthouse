"""Share finite Pass 3 administrative paths and native request limits."""

import re

from src.backend.services.api.registry_routes import UID

_IMPORT = re.compile(rf"/api/machines/{UID}/certificates")
_MANIFEST = re.compile(rf"/api/(?:agents|runtimes)/{UID}/capability-manifest")
_ACTIONS = re.compile(
    rf"/api/(?:runtimes/{UID}/enrollment-authorizations|enrollment-authorizations/{UID}/revoke|"
    rf"machines/{UID}/certificates|machine-certificates/{UID}/(?:activate|revoke|revocation-confirmations)|runtime-authentication-keys/{UID}/revoke|"
    rf"runtime-authentication-operations/{UID}/authorize-replacement|"
    rf"runtimes/{UID}/(?:integration|participation-mode|key-transitions)|runtime-key-transitions/{UID}/(?:activate|cancel))"
)


_EVIDENCE = re.compile(rf"/api/capability-manifest-revisions/{UID}/verifications(?:/withdrawal)?")


def runtime_owner_write(path: str) -> bool:
    """Recognize only individually implemented typed Runtime administration actions."""
    return any(pattern.fullmatch(path) for pattern in (_ACTIONS, _MANIFEST, _EVIDENCE))


def owner_body_limit(path: str) -> int:
    """Raise the limit only for exact certificate import and manifest publication."""
    return 32768 if _IMPORT.fullmatch(path) or _MANIFEST.fullmatch(path) else 4096

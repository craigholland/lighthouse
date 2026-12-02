"""Finite HTTP paths shared by the inherited Owner and CSRF guards."""

import re

UID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_TRANSITION = "(?:suspend|reactivate|retire)"
_WRITE = re.compile(
    rf"/api/(?:agents|machines|agents/{UID}/runtimes|"
    rf"(?:agents|runtimes|machines)/{UID}/{_TRANSITION}|"
    rf"runtimes/{UID}/machine-associations(?:/close)?)"
)


def registry_write(path: str) -> bool:
    """Recognize only exact implemented Registry POST targets."""
    return _WRITE.fullmatch(path) is not None

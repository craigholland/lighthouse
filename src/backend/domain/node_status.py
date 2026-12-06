"""Own desired Node availability independently of operational readiness."""

from enum import StrEnum


class NodeAvailability(StrEnum):
    """Persisted Owner intent; the first installation starts ENABLED."""

    ENABLED = "ENABLED"
    SUSPENDED = "SUSPENDED"

"""Define the native lifecycle vocabulary shared by Registry concepts."""

from enum import StrEnum


class RegistryStatus(StrEnum):
    """Registry status says nothing about current authentication or presence."""

    ACTIVE = "active"
    SUSPENDED = "suspended"
    RETIRED = "retired"


class RuntimeStatus(StrEnum):
    """Runtime registration does not establish enrollment or participation."""

    PENDING_ENROLLMENT = "pending_enrollment"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    RETIRED = "retired"


class LifecycleAction(StrEnum):
    """Explicit Owner choices, never unconstrained status patches."""

    SUSPEND = "suspend"
    REACTIVATE = "reactivate"
    RETIRE = "retire"


class AssociationCloseReason(StrEnum):
    """Keep durable context for exactly one irreversible closure."""

    EXPLICIT = "explicit"
    REASSIGNED = "reassigned"
    RUNTIME_RETIRED = "runtime_retired"
    MACHINE_RETIRED = "machine_retired"
    RECOVERY = "recovery"

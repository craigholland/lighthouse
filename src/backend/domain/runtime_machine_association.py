"""Preserve a Runtime's separate, historical Machine associations."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from src.backend.domain.registry_lifecycle import AssociationCloseReason


@dataclass(frozen=True, slots=True)
class RuntimeMachineAssociation:
    """One independent, never repurposed interval between Runtime and Machine.

    Attributes:
        uid: Independent Lighthouse identity.
        runtime_uid: Immutable participating Runtime.
        machine_uid: Immutable associated Machine.
        started_at: Database-clock UTC start instant.
        ended_at: Database-clock UTC end instant, absent while open.
        close_reason: Reason paired with the irreversible end instant.
    """

    uid: UUID
    runtime_uid: UUID
    machine_uid: UUID
    started_at: datetime
    ended_at: datetime | None = None
    close_reason: AssociationCloseReason | None = None

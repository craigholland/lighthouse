"""Represent an Owner-registered host independently of its network identity."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from src.backend.domain.registry_lifecycle import RegistryStatus


@dataclass(frozen=True, slots=True)
class Machine:
    """A physical or virtual registration, not a trusted or authenticated endpoint.

    Attributes:
        uid: Independent Lighthouse identity.
        name: Owner-supplied display label.
        registered_at: Database-clock UTC registration instant.
        retired_at: Database-clock UTC terminal retirement instant, if retired.
        description: Owner-supplied descriptive text.
        operating_system: Descriptive OS metadata, never an identity key.
        status: Registry lifecycle.
    """

    uid: UUID
    name: str
    registered_at: datetime
    description: str = ""
    operating_system: str = ""
    status: RegistryStatus = RegistryStatus.ACTIVE
    retired_at: datetime | None = None

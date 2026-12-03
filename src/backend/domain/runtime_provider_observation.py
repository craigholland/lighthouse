"""Carry only bounded metadata-only observations into Runtime connection management."""
from dataclasses import dataclass

from src.backend.domain.runtime_presence import ConnectorHealth, ContextAvailability, OperationalState


@dataclass(frozen=True, slots=True)
class ProviderFacts:
    """Separate independent facts from optional finite evidence; no Agent content."""

    health: ConnectorHealth
    availability: ContextAvailability
    operation: OperationalState
    diagnostic: str | None = None

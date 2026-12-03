"""Consume a selected, read-only Agent-host observer without provider SDK types."""
from typing import Protocol
from uuid import UUID

from src.backend.domain.runtime_provider_observation import ProviderFacts


class RuntimeProviderObserver(Protocol):
    """Own only an already-selected observer channel; never run, resume, or stop an Agent."""

    async def read(self, *, deadline: float) -> tuple[UUID, ProviderFacts]:
        """Report independently observed facts, tagged by observer reconnection generation."""
        ...

    async def close(self, *, deadline: float) -> None:
        """Dispose only the observer channel and its owned helper."""
        ...

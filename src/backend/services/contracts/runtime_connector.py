"""Consume one protected Runtime pulse channel for the autonomous Connector."""

from typing import Protocol

from src.backend.services.models.runtime_presence import PresenceObservation


class ConnectorPulsePort(Protocol):
    """Own a confirmed protected Session; allocate once or resume the exact pending intent."""

    async def next_envelope(self, *, deadline: float) -> int:
        """Return the authenticated Session-local next heartbeat sequence."""
        ...

    async def send(self, envelope: PresenceObservation, *, deadline: float) -> None:
        """Perform one journal step, never silently repeat an uncertain signed write."""
        ...

    async def close(self, *, deadline: float) -> None:
        """Stop only the Connector-owned journal and transport."""
        ...

"""Compose the bounded Windows Connector around an already-selected protected Runtime."""
import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from time import monotonic

from src.backend.domain.errors.runtime_client import (
    RuntimeJournalHeldError, RuntimePresenceRateLimitedError, RuntimeTransportUnconfirmedError,
)
from src.backend.domain.runtime_client_attempt import HeartbeatAttemptPhase, RuntimeAttemptPhase, RuntimeJournalBinding
from src.backend.infrastructure.adapters.runtime_request_preparation import RuntimeRequestPreparation
from src.backend.infrastructure.adapters.windows.custody import WindowsMachineChannel
from src.backend.infrastructure.adapters.windows.metadata_observer import WindowsCodexMetadataObserver
from src.backend.infrastructure.adapters.windows.runtime_journal import WindowsRuntimeJournal
from src.backend.services.models.runtime_presence import PresenceObservation
from src.backend.services.runtime_client import RuntimeClientSessions
from src.backend.services.runtime_connector import AutonomousRuntimeConnector
from src.backend.services.runtime_heartbeat_client import RuntimeHeartbeatClient


class WindowsBoundPulse:
    """Own one protected journal and one reopenable exact Machine wire channel."""

    def __init__(self, *, scope: RuntimeJournalBinding, origin: str, machine_fingerprint: str,
                 journal: WindowsRuntimeJournal,
                 open_wire: Callable[[float], Awaitable[WindowsMachineChannel]]) -> None:
        """Use only the operator-selected already provisioned key and certificate."""
        self._scope, self._origin, self._fingerprint = scope, origin, machine_fingerprint
        self._journal, self._open_wire = journal, open_wire
        self._wire: WindowsMachineChannel | None = None
        self._inspected = False

    async def _ensure_wire(self, deadline: float) -> WindowsMachineChannel:
        """Open exactly the same selected native wire after an explicitly bounded loss."""
        if self._wire is None:
            self._wire = await self._open_wire(deadline)
        return self._wire

    async def next_envelope(self, *, deadline: float) -> int:
        """Use confirmed Session state and inspect it once before inventing no authority."""
        state = await self._journal.load(self._scope, deadline=deadline)
        if state is None or state.phase is not RuntimeAttemptPhase.SESSION_CONFIRMED:
            raise RuntimeJournalHeldError("Explicit confirmed Session required for Connector")
        if not self._inspected and state.pending_heartbeat is None:
            wire = await self._ensure_wire(deadline)
            service = RuntimeClientSessions(origin=self._origin, scope=self._scope, machine_fingerprint=self._fingerprint,
                journal=self._journal, transport=wire, encoder=RuntimeRequestPreparation(self._origin,wire))
            try:
                await service.inspect(deadline=deadline)
            except RuntimeTransportUnconfirmedError:
                await self._close_wire(asyncio.get_running_loop().time()+2)
                raise
            state = await self._journal.load(self._scope, deadline=deadline)
            if state is None:
                raise RuntimeJournalHeldError("Confirmed Session unavailable after inspection")
            self._inspected = True
        return state.heartbeat_sequence+1

    async def send(self, envelope: PresenceObservation, *, deadline: float) -> None:
        """Drive one step, accounting for setup time after receiving the envelope."""
        received_at = monotonic()
        state = await self._journal.load(self._scope, deadline=deadline)
        if state is None or state.phase is not RuntimeAttemptPhase.SESSION_CONFIRMED:
            raise RuntimeJournalHeldError("Explicit confirmed Session required for Connector")
        wire = await self._ensure_wire(deadline)
        client = RuntimeHeartbeatClient(scope=self._scope, origin=self._origin, machine_fingerprint=self._fingerprint,
            journal=self._journal, transport=wire, encoder=RuntimeRequestPreparation(self._origin,wire))
        try:
            pending = state.pending_heartbeat
            if pending is not None and pending.phase in (
                HeartbeatAttemptPhase.MUTATION_UNCERTAIN, HeartbeatAttemptPhase.RECOVERY_ISSUANCE_UNCERTAIN,
            ):
                await client.recover(deadline=deadline)
            else:
                await client.pulse(envelope, deadline=deadline, observation_received_at=received_at)
        except RuntimePresenceRateLimitedError:
            # A verified response did not break the selected Machine channel.
            # Keep the journal and let the independent schedule run again.
            raise
        except (RuntimeTransportUnconfirmedError, asyncio.CancelledError):
            await self._close_wire(asyncio.get_running_loop().time()+2)
            raise

    async def _close_wire(self, deadline: float) -> None:
        """Terminate and clear only this Connector's owned Machine wire process."""
        existing, self._wire = self._wire, None
        if existing is not None:
            await existing.close(deadline=deadline)

    async def close(self, *, deadline: float) -> None:
        """Close owned handles within independent bounds, never deregister the Runtime."""
        await asyncio.gather(self._close_wire(deadline), self._journal.close(deadline=deadline))


async def run_selected_connector(
    *, scope: RuntimeJournalBinding, powershell: Path, journal_root: Path, origin: str,
    machine_fingerprint: str, adapter_version: str, environment_fingerprint: str,
    observer: WindowsCodexMetadataObserver, open_wire: Callable[[float], Awaitable[WindowsMachineChannel]],
    stop: asyncio.Event,
) -> None:
    """Run only with an explicitly selected, already-confirmed Session, never auto-enroll.

    This source composition does not register a service, start a host, obtain
    credentials, or authorize an actual Agent connection.
    """
    deadline = asyncio.get_running_loop().time()+5
    journal = await WindowsRuntimeJournal.open(powershell, journal_root, scope, deadline=deadline)
    pulse = WindowsBoundPulse(scope=scope, origin=origin, machine_fingerprint=machine_fingerprint,
                              journal=journal, open_wire=open_wire)
    connector = AutonomousRuntimeConnector(observer, pulse,
        adapter_version=adapter_version, environment_fingerprint=environment_fingerprint)
    await connector.run(stop)

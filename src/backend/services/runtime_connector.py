"""Run independent heartbeat and read-only observation schedules with bounded custody."""
import asyncio
from dataclasses import dataclass, replace
from typing import Protocol
from uuid import UUID, uuid4

from src.backend.domain.errors.runtime_client import RuntimeClientProtocolError, RuntimeJournalHeldError, RuntimeTransportUnconfirmedError
from src.backend.domain.runtime_presence import ConnectorHealth, ContextAvailability, OperationalState
from src.backend.domain.runtime_provider_observation import ProviderFacts
from src.backend.services.contracts.runtime_provider_observer import RuntimeProviderObserver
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


@dataclass(frozen=True, slots=True)
class _Observation:
    """Keep independent observation clocks and samples, not long-lived Agent content."""

    generation: UUID
    facts: ProviderFacts
    measured: float
    sample_sequence: int | None
    availability_sample_uid: UUID
    operation_sample_uid: UUID


class AutonomousRuntimeConnector:
    """Keep heartbeat scheduling independent of UI and the read-only observer."""

    def __init__(self, observer: RuntimeProviderObserver, pulse: ConnectorPulsePort, *,
                 adapter_version: str, environment_fingerprint: str, interval: float = 15,
                 timeout: float = 5) -> None:
        """Use only explicitly selected channels and finite G1 configuration."""
        if not 0 < timeout <= 5 or not 0 < interval <= 15:
            raise ValueError("Invalid bounded Connector schedule")
        self._observer, self._pulse = observer, pulse
        self._adapter_version, self._environment_fingerprint = adapter_version, environment_fingerprint
        self._interval, self._timeout = interval, timeout
        self._latest: _Observation | None = None

    async def run(self, stop: asyncio.Event) -> None:
        """Drive independent loops and stop only their explicit owned channels."""
        try:
            async with asyncio.TaskGroup() as group:
                sampling = group.create_task(self._observe(stop))
                sending = group.create_task(self._drive(stop))
                await stop.wait()
                sampling.cancel()
                sending.cancel()
        finally:
            deadline = asyncio.get_running_loop().time() + self._timeout
            await asyncio.gather(self._observer.close(deadline=deadline), self._pulse.close(deadline=deadline))

    async def _observe(self, stop: asyncio.Event) -> None:
        """Bound each read without blocking the separately scheduled lease pulse."""
        loop = asyncio.get_running_loop()
        while not stop.is_set():
            started = loop.time()
            try:
                deadline = started+self._timeout
                async with asyncio.timeout_at(deadline):
                    generation, facts = await self._observer.read(deadline=deadline)
            except (TimeoutError, OSError, RuntimeTransportUnconfirmedError, RuntimeClientProtocolError):
                generation = self._latest.generation if self._latest is not None else uuid4()
                facts = ProviderFacts(ConnectorHealth.DEGRADED, ContextAvailability.UNKNOWN,
                                      OperationalState.UNKNOWN, "observation_timed_out")
            self._latest = _Observation(generation, facts, loop.time(), None, uuid4(), uuid4())
            await asyncio.sleep(max(0.0, started+self._interval-loop.time()))

    async def _drive(self, stop: asyncio.Event) -> None:
        """Send signed renewals even while observer readiness is unknown."""
        loop = asyncio.get_running_loop()
        next_pulse = loop.time()
        while not stop.is_set():
            now = loop.time()
            deadline = now + self._timeout
            try:
                async with asyncio.timeout_at(deadline):
                    sequence = await self._pulse.next_envelope(deadline=deadline)
                    await self._pulse.send(self._envelope(now, sequence), deadline=deadline)
            except (TimeoutError, RuntimeTransportUnconfirmedError):
                pass  # The port owns a journal and reconciles before repeating any work.
            except (RuntimeClientProtocolError, RuntimeJournalHeldError):
                stop.set()
                return
            next_pulse += self._interval
            if next_pulse < loop.time():
                next_pulse = loop.time() + self._interval
            await asyncio.sleep(max(0.0, next_pulse-loop.time()))

    def _envelope(self, now: float, sequence: int) -> PresenceObservation:
        """Project independent measurements, and never infer actual context incarnation."""
        latest = self._latest
        if latest is None:
            latest = _Observation(
                uuid4(), ProviderFacts(ConnectorHealth.DEGRADED, ContextAvailability.UNKNOWN,
                                       OperationalState.UNKNOWN, "generation_unconfirmed"),
                now, None, uuid4(), uuid4(),
            )
        if latest.sample_sequence is None:
            latest = replace(latest, sample_sequence=sequence)
        self._latest = latest
        age = max(0, int((now-latest.measured)*1000))
        def dimension(sample_uid, counter, value, measured_age, diagnostic=None):
            """Create independently identified, bounded adapter evidence."""
            return {"sample_uid":sample_uid, "sequence":counter, "age_ms":measured_age, "value":value,
                    "source":"adapter_observed", "inference":None, "diagnostic_code":diagnostic}
        return PresenceObservation(
            sample_uid=uuid4(), sequence=sequence, context_generation_uid=None, context_generation_source="unknown",
            observer_generation_uid=latest.generation, adapter_version=self._adapter_version,
            environment_fingerprint=self._environment_fingerprint, manifest_revision_uid=None,
            connector_health=dimension(uuid4(), sequence, latest.facts.health, 0, latest.facts.diagnostic),
            context_availability=dimension(latest.availability_sample_uid, latest.sample_sequence, latest.facts.availability, age,
                                           latest.facts.diagnostic),
            operational_state=dimension(latest.operation_sample_uid, latest.sample_sequence, latest.facts.operation, age,
                                        latest.facts.diagnostic),
            capability_proposals=(), technical_reports=(),
        )

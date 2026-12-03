"""Verify observation and pulse schedules independently with entirely synthetic ports."""

import asyncio
import unittest
from uuid import uuid4

from src.backend.domain.runtime_presence import ConnectorHealth, ContextAvailability, OperationalState
from src.backend.domain.runtime_provider_observation import ProviderFacts
from src.backend.services.runtime_connector import AutonomousRuntimeConnector


class _BlockedObserver:
    def __init__(self):
        self.ready = asyncio.Event()
        self.closed = False
        self.generation = uuid4()

    async def read(self, *, deadline: float):
        await self.ready.wait()
        return self.generation, ProviderFacts(ConnectorHealth.HEALTHY,ContextAvailability.AVAILABLE,OperationalState.IDLE)

    async def close(self, *, deadline: float):
        self.closed = True


class _ObservedPulse:
    def __init__(self):
        self.envelopes = []
        self.three = asyncio.Event()
        self.ready = asyncio.Event()
        self.closed = False

    async def next_envelope(self, *, deadline: float) -> int:
        return len(self.envelopes) + 1

    async def send(self, envelope, *, deadline: float):
        self.envelopes.append(envelope)
        if len(self.envelopes) >= 3:
            self.three.set()
        if envelope.context_availability.value is ContextAvailability.AVAILABLE:
            self.ready.set()

    async def close(self, *, deadline: float):
        self.closed = True


class AutonomousRuntimeConnectorTests(unittest.IsolatedAsyncioTestCase):
    async def test_observer_timeout_never_delays_pulses_or_invents_incarnation(self):
        observer, pulse, stop = _BlockedObserver(), _ObservedPulse(), asyncio.Event()
        connector = AutonomousRuntimeConnector(observer,pulse,adapter_version="test",environment_fingerprint="1"*64,
                                                interval=.015,timeout=.08)
        running = asyncio.create_task(connector.run(stop))
        try:
            await asyncio.wait_for(pulse.three.wait(), 1)
            self.assertTrue(all(item.context_availability.value is ContextAvailability.UNKNOWN
                                for item in pulse.envelopes))
            observer.ready.set()
            await asyncio.wait_for(pulse.ready.wait(), 1)
            self.assertIsNone(pulse.envelopes[-1].context_generation_uid)
            self.assertEqual(pulse.envelopes[-1].observer_generation_uid, observer.generation)
        finally:
            stop.set()
            await asyncio.wait_for(running,1)
        self.assertTrue(observer.closed and pulse.closed)

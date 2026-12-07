"""Own good-faith operational observations independently of Runtime authority."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.runtime_participation import ObservationInvariantError
from src.backend.domain.runtime_participation import ConnectionState


class OperationalState(StrEnum):
    """Current work observation, never Session validity or administrative authority."""

    IDLE = "IDLE"
    BUSY = "BUSY"
    AWAITING_INPUT = "AWAITING_INPUT"
    UNKNOWN = "UNKNOWN"


class ObservationSource(StrEnum):
    """Integration-declared source, not independently verified host capability."""

    RUNTIME_REPORTED = "RUNTIME_REPORTED"
    HOST_OBSERVED = "HOST_OBSERVED"


@dataclass(frozen=True, slots=True)
class RuntimeObservation:
    """Latest native observation of one Runtime; no independent entity identity."""

    runtime_uid: UUID
    state: OperationalState
    observed_datetime: datetime
    source: ObservationSource

    def __post_init__(self) -> None:
        """Require Node-stamped timezone-aware UTC evidence."""
        when = self.observed_datetime
        if when.tzinfo is None or when.utcoffset() != timedelta(0):
            raise ObservationInvariantError(error_messages.OBSERVATION_REQUIRES_TIMEZONE_AWARE_UTC)

    def fresh_at(self, now: datetime) -> bool:
        """Require evidence no older than 60 seconds; impose no BUSY duration cap."""
        return timedelta(0) <= now - self.observed_datetime <= timedelta(seconds=60)


@dataclass(frozen=True, slots=True)
class RuntimeObservationSnapshot:
    """Atomic Redis observation/current-slot projection; no bearer/digest exposed."""

    observation: RuntimeObservation | None
    connection_state: ConnectionState
    from_current_session: bool

    def state_at(self, now: datetime) -> OperationalState:
        """Keep old Session/source/time diagnostic while presenting honest UNKNOWN."""
        if (self.from_current_session and self.connection_state is not ConnectionState.DISCONNECTED
                and self.observation is not None and self.observation.fresh_at(now)):
            return self.observation.state
        return OperationalState.UNKNOWN

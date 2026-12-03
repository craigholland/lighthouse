"""Represent current Session presence separately from historical Session receipts."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid5

from src.backend.domain.runtime_session import RuntimeFence

HEARTBEAT_INTERVAL = timedelta(seconds=15)
SESSION_LEASE = timedelta(seconds=60)
OBSERVATION_FRESHNESS = timedelta(seconds=30)
MISSED_HEARTBEATS_DIAGNOSTIC = 4
MAX_SEQUENCE = 2**63 - 1


class ConnectionState(StrEnum):
    """Describe authoritative Session eligibility, never a client report."""

    CONNECTED = "connected"
    SESSION_EXPIRED = "session_expired"
    DISCONNECTED = "disconnected"


class ConnectorHealth(StrEnum):
    """Describe reported integration health independently of Agent availability."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    INTEGRATION_FAILURE = "integration_failure"
    UNKNOWN = "unknown"


class ContextAvailability(StrEnum):
    """Describe whether the configured Agent context can currently be observed."""

    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


class OperationalState(StrEnum):
    """Describe observed execution without inferring an assignment or progress."""

    IDLE = "idle"
    BUSY = "busy"
    AWAITING_INPUT = "awaiting_input"
    PAUSED = "paused"
    UNKNOWN = "unknown"


class ParticipationMode(StrEnum):
    """Represent persistent Owner intent, never a Connector observation."""

    NORMAL = "normal"
    DRAINING = "draining"


class ObservationSource(StrEnum):
    """Attribute a report without claiming it independently proves freshness."""

    ADAPTER_OBSERVED = "adapter_observed"
    AGENT_REPORTED = "agent_reported"
    ADAPTER_INFERRED = "adapter_inferred"


@dataclass(frozen=True, slots=True)
class RuntimeParticipation:
    """Keep the version and attribution of a Runtime's most recent Owner mode change."""

    mode: ParticipationMode
    version: int
    owner_operation_uid: UUID | None
    changed_at: datetime | None
    recovery_uid: UUID | None = None


@dataclass(frozen=True, slots=True)
class PresenceIntent:
    """Correlate one frozen heartbeat and, optionally, one recovery attempt."""

    session_uid: UUID
    number: int
    recovery_number: int | None = None

    def __post_init__(self) -> None:
        """Reject an exhausted, nonpositive, or non-integer signed counter."""
        if type(self.number) is not int or not 1 <= self.number <= MAX_SEQUENCE:
            raise ValueError("Presence intent must be a positive signed 64-bit integer")
        recovery = self.recovery_number
        if recovery is not None and (type(recovery) is not int or not 1 <= recovery <= MAX_SEQUENCE):
            raise ValueError("Presence recovery must be a positive signed 64-bit integer")

    @property
    def uid(self) -> UUID:
        """Derive the public transient heartbeat identity."""
        return uuid5(self.session_uid, f"lighthouse-presence-intent-v1:{self.number}")

    @property
    def recovery_uid(self) -> UUID | None:
        """Derive the recovery identity without changing its parent identity."""
        if self.recovery_number is None:
            return None
        return uuid5(self.uid, f"lighthouse-presence-recovery-v1:{self.recovery_number}")


@dataclass(frozen=True, slots=True)
class HeartbeatReceipt:
    """Record the original successful result without recomputing its lease."""

    intent_uid: UUID
    intent_number: int
    sequence: int
    sample_uid: UUID
    accepted_at: datetime
    lease_expires_at: datetime
    request_fingerprint: str = ""
    participation_mode: ParticipationMode = ParticipationMode.NORMAL
    participation_version: int = 0


@dataclass(frozen=True, slots=True)
class RuntimeSessionPresence:
    """Hold the current state of an existing exact Session, not a second slot.

    The verifier is the hash of the Session's original execution secret. Readers
    may project public metadata without reading it. A redacted verifier never
    authorizes new presence.
    """

    uid: UUID
    session_uid: UUID
    runtime_uid: UUID
    integration_uid: UUID | None
    fence: RuntimeFence
    current_lease_expires_at: datetime
    execution_verifier: bytes | None = field(repr=False)
    sequence: int = 0
    last_receipt: HeartbeatReceipt | None = None
    closed_intent_number: int = 0


def project_connection(
    *, authority_current: bool, open_session: bool, lease_expires_at: datetime | None, now: datetime,
) -> ConnectionState:
    """Project connection from authoritative inputs after checking protection and fencing."""
    if not authority_current or not open_session or lease_expires_at is None:
        return ConnectionState.DISCONNECTED
    if now >= lease_expires_at:
        return ConnectionState.SESSION_EXPIRED
    return ConnectionState.CONNECTED


def observation_fresh_until(
    *, lease_expires_at: datetime, accepted_at: datetime, reported_age: timedelta,
) -> datetime:
    """Bound one newly accepted sample by its own reported age and current lease."""
    if reported_age < timedelta(0):
        raise ValueError("Observation age cannot be negative")
    return min(lease_expires_at, accepted_at + max(timedelta(0), OBSERVATION_FRESHNESS - reported_age))

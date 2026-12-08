"""Own native-interface Runtime challenge, authentication and access representations."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, SecretStr

from src.backend.domain.runtime_participation import ConnectionState
from src.backend.domain.runtime_observation import OperationalState, ObservationSource, RuntimeObservation


class RuntimeChallengeView(BaseModel):
    """Public exact bytes for a short-lived programmatic signature operation."""

    model_config = ConfigDict(frozen=True, extra="forbid", from_attributes=True)
    uid: UUID
    runtime_uid: UUID
    credential_uid: UUID
    payload: bytes
    expires_datetime: datetime


class RuntimeAuthentication(BaseModel):
    """Present a signature without sending the Runtime's private key to Node."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    runtime_uid: UUID
    challenge_uid: UUID
    signature: bytes


class RuntimeSessionView(BaseModel):
    """Return an opaque integration-only Session token, never ordinary Agent text."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    runtime_uid: UUID
    credential_uid: UUID
    token: SecretStr
    expires_datetime: datetime
    heartbeat_interval_seconds: int = 15


class RuntimeAccessView(BaseModel):
    """Present current self-access without revealing bearer tokens or other Runtimes."""

    model_config = ConfigDict(frozen=True, extra="forbid", from_attributes=True)
    runtime_uid: UUID
    credential_uid: UUID
    expires_datetime: datetime
    connection_state: ConnectionState


class RuntimePossessionView(BaseModel):
    """Represent current key-possession evidence for the internal Backend caller."""

    model_config = ConfigDict(frozen=True, extra="forbid", from_attributes=True)
    runtime_uid: UUID
    credential_uid: UUID
    established_datetime: datetime


class RuntimeObservationReport(BaseModel):
    """Integration-supplied state/source; Node derives identity and UTC receipt time."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    state: OperationalState
    source: ObservationSource


class RuntimeOperationalView(BaseModel):
    """Owner snapshot, separating unverifiable connection from stale observation."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    runtime_uid: UUID
    connection_state: ConnectionState | None
    operational_state: OperationalState
    observation: RuntimeObservation | None
    stale: bool

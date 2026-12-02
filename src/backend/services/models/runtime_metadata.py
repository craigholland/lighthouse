"""Validate the ordinary Owner-facing public Runtime read models."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime

from src.backend.domain.runtime_authentication_metadata import (
    AuditEvidence, AuthenticationOperationEvidence, AuthorizationEvidence, KeyEvidence, LeaseEvidence,
)
from src.backend.domain.registry_lifecycle import RuntimeStatus
from src.backend.services.models.runtime_enrollment import Fingerprint, TransitionView
from src.backend.services.models.runtime_sessions import ProtocolModel


class RuntimeAuthenticationView(ProtocolModel):
    """Expose public registry and authority history, rather than availability."""

    runtime_uid: UUID
    lifecycle: RuntimeStatus
    authority_epoch: int
    observed_at: datetime
    history_limit: Literal[128] = 128
    authorizations: tuple[AuthorizationEvidence,...]
    keys: tuple[KeyEvidence,...]
    sessions: tuple[LeaseEvidence,...]
    operations: tuple[AuthenticationOperationEvidence,...]
    transitions: tuple[TransitionView,...]
    audit: tuple[AuditEvidence,...]


class NetworkRevocationObservation(ProtocolModel):
    """Record a human attestation of an external fresh mTLS rejection."""

    fingerprint: Fingerprint
    observed_at: AwareDatetime
    result: Literal["fresh_tls_connection_rejected"]

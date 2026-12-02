"""Identify an immutable Owner selection of one exact Runtime context."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RuntimeIntegrationSelection:
    """Describe a public provider binding without secrets or local OS references.

    The context is an opaque provider identifier, not a context incarnation.
    The configuration fingerprint excludes manifests and ephemeral observations.
    """

    adapter_id: str
    adapter_version: str
    protocol_profile_digest: str
    configuration_fingerprint: str
    environment_uid: UUID
    context_id: str


@dataclass(frozen=True, slots=True)
class RuntimeIntegrationBinding:
    """Retain one attributable binding revision and its one-way closure."""

    uid: UUID
    runtime_uid: UUID
    agent_uid: UUID
    selection: RuntimeIntegrationSelection
    owner_operation_uid: UUID
    bound_at: datetime
    closed_at: datetime | None = None

"""Describe the Owner binding storage capability consumed by Registry services."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.runtime_integration import RuntimeIntegrationBinding


class RuntimeIntegrationStore(Protocol):
    """Share the caller's transaction and keep only one open exact binding.

    Call writes after the installation and Registry locks. Flush failures become
    sanitized persistence errors or the corresponding integration conflict.
    Never commit, inspect a provider, or change Session authority independently.
    """

    def current(self, runtime_uid: UUID, *, lock: bool) -> RuntimeIntegrationBinding | None:
        """Read the current revision; only serialized write callers request row locks."""
        ...

    def append(self, binding: RuntimeIntegrationBinding) -> None:
        """Append an open revision; never upsert or replace historical content."""
        ...

    def close(self, binding_uid: UUID, closed_at: datetime) -> bool:
        """Close precisely one open revision; false means it was absent or already closed."""
        ...

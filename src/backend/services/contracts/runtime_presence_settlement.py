"""Consume same-scope observation persistence and the authoritative Owner mode snapshot."""

from datetime import datetime, timedelta
from typing import Protocol

from src.backend.domain.runtime_presence import RuntimeParticipation
from src.backend.services.models.runtime_presence import PresenceIssuanceInput, PresenceObservation


class PresenceObservationSink(Protocol):
    """Record typed observations without making network calls or committing independently."""

    def record(
        self, issuance: PresenceIssuanceInput, observation: PresenceObservation, *,
        accepted_at: datetime, lease_expires_at: datetime, proof_elapsed: timedelta,
    ) -> RuntimeParticipation:
        """Save advancing dimensions with the server proof age and read exact Owner mode.

        proof_elapsed is the nonnegative, authoritative issue-to-settlement
        interval for this exact proof, not an input from the Connector.
        """
        ...

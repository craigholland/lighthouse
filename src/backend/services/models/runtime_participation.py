"""Validate the explicit Owner participation command."""

from src.backend.domain.runtime_presence import ParticipationMode
from src.backend.services.models.runtime_sessions import Counter, ProtocolModel


class ChangeParticipation(ProtocolModel):
    """Allow only the two Owner modes and an explicit compare-and-set version."""

    expected_version: Counter
    mode: ParticipationMode

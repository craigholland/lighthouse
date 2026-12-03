"""Plan recovery without trusting old authority or reconstructing lost content."""

from dataclasses import dataclass
from uuid import UUID

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.runtime_trust_inventory import (
    ManifestCapture, ParticipationCapture, Pass4TrustCapture, VerificationCapture,
)


@dataclass(frozen=True, slots=True)
class RecoveredParticipation:
    """Project one surviving Runtime's exact mode or a conservative hold."""

    runtime_uid: UUID
    mode: str
    version: int
    captured: ParticipationCapture | None
    held: bool


@dataclass(frozen=True, slots=True)
class RecoveredPass4:
    """Keep exact known gaps and their immutable source identities."""

    modes: tuple[RecoveredParticipation, ...]
    manifest_gaps: tuple[ManifestCapture, ...]
    verification_gaps: tuple[VerificationCapture, ...]


def _mode(old: ParticipationCapture, captured: ParticipationCapture | None) -> RecoveredParticipation:
    """An ambiguous equal version or an absent public fact cannot grant Normal."""
    same = captured == old
    if same or captured is not None and captured.version > old.version:
        return RecoveredParticipation(old.runtime_uid, captured.mode, captured.version, captured, False)
    seen = max(old.version, captured.version if captured is not None else 0)
    if seen >= 2**63-1:
        raise OwnerRecoveryRequiredError()
    return RecoveredParticipation(old.runtime_uid, "draining", seen+1, captured, True)


def _manifest_gaps(captured: tuple[ManifestCapture, ...], resident: tuple[ManifestCapture, ...]) -> tuple[ManifestCapture, ...]:
    """Verify immutable scope, then retain any absent captured head as a floor."""
    by_subject = {(row.agent_uid, row.runtime_uid):row for row in resident}
    retained = {row.uid:row for row in resident}
    known = {row.revision_uid:row for row in resident}
    gaps = []
    for row in captured:
        scope = (row.agent_uid, row.runtime_uid)
        other = by_subject.get(scope)
        same_revision = known.get(row.revision_uid)
        if ((row.uid in retained and (retained[row.uid].agent_uid, retained[row.uid].runtime_uid) != scope)
                or (other is not None and (other.uid != row.uid or other.high_water > row.high_water))
                or (same_revision is not None and same_revision != row)
                or (other is not None and other.high_water == row.high_water and other != row)):
            raise OwnerRecoveryRequiredError()
        if other != row:
            gaps.append(row)
    return tuple(gaps)


def plan_pass4_recovery(captured: Pass4TrustCapture, resident: Pass4TrustCapture) -> RecoveredPass4:
    """Compare an independently protected capture with the recovered database.

    It reads no credentials and confers no trust. The caller must own the
    exceptional recovery transaction and check installation identity first.
    """
    modes = {row.runtime_uid:row for row in captured.modes}
    changes = tuple(_mode(row, modes.get(row.runtime_uid)) for row in resident.modes)
    retained = {row.uid:row for row in resident.verification_heads}
    gaps = []
    for row in captured.verification_heads:
        if row.uid in retained:
            if retained[row.uid] != row:
                raise OwnerRecoveryRequiredError()
        else:
            gaps.append(row)
    return RecoveredPass4(changes, _manifest_gaps(captured.manifest_heads,resident.manifest_heads), tuple(gaps))

"""Persist the bounded metadata-only observation and read the independent Owner mode."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, insert, or_, select, tuple_, update
from sqlalchemy.orm import Session

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_presence import RuntimePresenceConflictError
from src.backend.domain.runtime_presence import ParticipationMode, RuntimeParticipation, observation_fresh_until
from src.backend.infrastructure.database.models.registry_records import RuntimeRecord
from src.backend.infrastructure.database.models.runtime_presence_records import (
    RuntimeIntegrationRecord, RuntimeObservationRecord as History, RuntimeSessionPresenceRecord as Current,
)
from src.backend.infrastructure.database.repositories._operations import operation
from src.backend.services.models.runtime_presence import PresenceIssuanceInput, PresenceObservation

_DIMENSIONS = ("connector_health", "context_availability", "operational_state")
_DIMENSION_VALUE = ("value", "source", "inference", "diagnostic_code")
_HISTORY_LIMIT = 256
_HISTORY_AGE = timedelta(days=7)


def _semantic(snapshot: dict) -> tuple:
    """Compare meaningful fact and provenance changes, excluding fresh timestamps."""
    return (
        snapshot["observer_generation_uid"], snapshot["context_generation_source"],
        snapshot["environment_fingerprint"], snapshot["adapter_version"],
        snapshot["manifest_revision_uid"], snapshot["capability_proposals"], snapshot["technical_reports"],
        *(tuple(snapshot[name][field] for field in _DIMENSION_VALUE) for name in _DIMENSIONS),
    )


def merge_observation(previous: dict | None, observation: PresenceObservation, *,
                      now: datetime, lease: datetime, proof_elapsed: timedelta = timedelta(0)) -> tuple[dict, bool]:
    """Keep independent sample high-water marks without re-aging repeated samples."""
    if proof_elapsed < timedelta(0):
        raise ValueError("Negative presence proof age")
    incoming = observation.model_dump(mode="json")
    if previous is not None and (previous["sample_uid"] == incoming["sample_uid"]
                                 or previous["sequence"] >= incoming["sequence"]):
        raise RuntimePresenceConflictError()
    for name in _DIMENSIONS:
        fresh = incoming[name]
        retained = previous[name] if previous else None
        if retained and fresh["sample_uid"] == retained["sample_uid"] and (
            fresh["sequence"] != retained["sequence"]
            or any(fresh[key] != retained[key] for key in _DIMENSION_VALUE)
        ):
            raise RuntimePresenceConflictError()
        if retained and (fresh["sample_uid"] == retained["sample_uid"] or fresh["sequence"] <= retained["sequence"]):
            incoming[name] = retained
            continue
        fresh["accepted_at"] = now.isoformat()
        fresh["observer_generation_uid"] = incoming["observer_generation_uid"]
        fresh["valid_until"] = observation_fresh_until(
            lease_expires_at=lease, accepted_at=now,
            reported_age=timedelta(milliseconds=min(fresh["age_ms"], 30_000)) + proof_elapsed,
        ).isoformat()
    return incoming, previous is None or _semantic(incoming) != _semantic(previous)


class SqlRuntimeObservations:
    """Write only scoped metadata, in the same transaction as the signed renewal."""

    def __init__(self, db: Session) -> None:
        """Retain the existing per-request SQLAlchemy session."""
        self._db = db

    def record(
        self, issuance: PresenceIssuanceInput, observation: PresenceObservation, *,
        accepted_at: datetime, lease_expires_at: datetime, proof_elapsed: timedelta,
    ) -> RuntimeParticipation:
        """Record advancing dimensions and at most one meaningful history row."""
        row = select(Current.uid, Current.observation_snapshot, RuntimeIntegrationRecord.adapter_version,
            RuntimeRecord.participation_mode, RuntimeRecord.participation_version,
            RuntimeRecord.participation_owner_operation_uid, RuntimeRecord.participation_changed_at,
        ).select_from(Current).join(RuntimeRecord, RuntimeRecord.uid == Current.runtime_uid).join(
            RuntimeIntegrationRecord, RuntimeIntegrationRecord.uid == Current.integration_uid,
        ).where(Current.session_uid == issuance.session_uid, Current.runtime_uid == issuance.runtime_uid,
                Current.integration_uid == issuance.integration_uid, RuntimeIntegrationRecord.closed_at.is_(None),
        ).with_for_update(of=Current)
        with operation(self._db):
            result = self._db.execute(row).one_or_none()
            if result is None or result.adapter_version != observation.adapter_version:
                raise RuntimePresenceConflictError()
            try:
                snapshot, changed = merge_observation(result.observation_snapshot, observation,
                                                       now=accepted_at, lease=lease_expires_at, proof_elapsed=proof_elapsed)
                mode = RuntimeParticipation(ParticipationMode(result.participation_mode),
                                            result.participation_version, result.participation_owner_operation_uid,
                                            result.participation_changed_at)
            except (ValueError, KeyError, TypeError):
                raise PersistenceError() from None
            self._db.execute(update(Current).where(Current.uid == result.uid).values(observation_snapshot=snapshot))
            if changed:
                self._db.execute(insert(History).values(
                    uid=uuid4(), presence_uid=result.uid, runtime_uid=issuance.runtime_uid,
                    integration_uid=issuance.integration_uid, recorded_at=accepted_at, snapshot=snapshot,
                ))
            older = select(History.uid).where(History.runtime_uid == issuance.runtime_uid).order_by(
                History.recorded_at.desc(), History.uid.desc(),
            ).offset(_HISTORY_LIMIT)
            self._db.execute(delete(History).where(
                History.runtime_uid == issuance.runtime_uid,
                or_(History.recorded_at < accepted_at - _HISTORY_AGE, History.uid.in_(older)),
            ))
            return mode

    def history(self, runtime_uid: UUID, now: datetime, before: UUID | None) -> dict | None:
        """Return bounded historical observations, not current states or credentials."""
        cutoff = now - _HISTORY_AGE
        with operation(self._db):
            query = select(History.uid, History.integration_uid, History.recorded_at, History.snapshot).where(
                History.runtime_uid == runtime_uid, History.recorded_at >= cutoff,
            )
            if before is not None:
                cursor = self._db.execute(select(History.recorded_at, History.uid).where(
                    History.runtime_uid == runtime_uid, History.uid == before, History.recorded_at >= cutoff,
                )).one_or_none()
                if cursor is None:
                    return None
                query = query.where(tuple_(History.recorded_at, History.uid) < tuple_(*cursor))
            rows = self._db.execute(query.order_by(History.recorded_at.desc(), History.uid.desc()).limit(129)).mappings().all()
            return {"items":[dict(row) for row in rows[:128]], "before":rows[127]["uid"] if len(rows)>128 else None}

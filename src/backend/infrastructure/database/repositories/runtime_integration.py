"""Persist the exact public Runtime integration revision without independent commits."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import insert, select, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.backend.domain.errors.runtime_presence import RuntimeIntegrationConflictError
from src.backend.domain.runtime_integration import RuntimeIntegrationBinding, RuntimeIntegrationSelection
from src.backend.infrastructure.database.models.runtime_presence_records import RuntimeIntegrationRecord as Record
from src.backend.infrastructure.database.repositories._operations import operation


class SqlRuntimeIntegrationStore:
    """Read, append, or close only the binding selected by the caller."""

    def __init__(self, session: Session) -> None:
        """Keep the worker-local Session shared with Owner and Registry repositories."""
        self._db = session

    def current(self, runtime_uid: UUID, *, lock: bool) -> RuntimeIntegrationBinding | None:
        """Return the open exact Runtime binding, never a historical fallback."""
        query = select(Record).where(Record.runtime_uid == runtime_uid, Record.closed_at.is_(None))
        if lock:
            query = query.with_for_update(of=Record)
        with operation(self._db):
            row = self._db.scalar(query)
            if row is None:
                return None
            return self._binding(row)

    @staticmethod
    def _binding(row: Record) -> RuntimeIntegrationBinding:
        """Keep an exact integration identity and sanitized selector."""
        return RuntimeIntegrationBinding(
            row.uid, row.runtime_uid, row.agent_uid,
            RuntimeIntegrationSelection(row.adapter_id, row.adapter_version, row.protocol_profile_digest,
                                        row.configuration_fingerprint, row.environment_uid, row.context_id),
            row.owner_operation_uid, row.bound_at, row.closed_at,
        )

    def receipt(self, operation_uid: UUID) -> RuntimeIntegrationBinding | None:
        """Return only the exact public revision committed by this Owner operation."""
        with operation(self._db):
            row = self._db.scalar(select(Record).where(Record.owner_operation_uid == operation_uid))
            return None if row is None else self._binding(row)

    def history(self, runtime_uid: UUID, before: UUID | None) -> dict | None:
        """Return at most 128 exact public history rows scoped to this Runtime."""
        with operation(self._db):
            query = select(Record).where(Record.runtime_uid == runtime_uid)
            if before is not None:
                cursor = self._db.execute(select(Record.bound_at, Record.uid).where(
                    Record.runtime_uid == runtime_uid, Record.uid == before,
                )).one_or_none()
                if cursor is None:
                    return None
                query = query.where(tuple_(Record.bound_at, Record.uid) < tuple_(*cursor))
            rows = self._db.scalars(query.order_by(Record.bound_at.desc(), Record.uid.desc()).limit(129)).all()
            return {"items":[self._binding(row) for row in rows[:128]], "before":rows[127].uid if len(rows)>128 else None}

    def append(self, binding: RuntimeIntegrationBinding) -> None:
        """Persist one open revision and translate only the known uniqueness conflicts."""
        if binding.closed_at is not None:
            raise RuntimeIntegrationConflictError()
        chosen = binding.selection
        with operation(self._db):
            try:
                self._db.execute(insert(Record).values(
                    uid=binding.uid, runtime_uid=binding.runtime_uid, agent_uid=binding.agent_uid,
                    adapter_id=chosen.adapter_id, adapter_version=chosen.adapter_version,
                    protocol_profile_digest=chosen.protocol_profile_digest,
                    configuration_fingerprint=chosen.configuration_fingerprint, environment_uid=chosen.environment_uid,
                    context_id=chosen.context_id, owner_operation_uid=binding.owner_operation_uid,
                    bound_at=binding.bound_at,
                ))
            except IntegrityError as error:
                name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
                if name in {"uq_runtime_integration_current", "uq_runtime_context_current",
                            "uq_runtime_integration_owner_operation", "fk_runtime_integration_exact_agent"}:
                    raise RuntimeIntegrationConflictError() from None
                raise

    def close(self, binding_uid: UUID, closed_at: datetime) -> bool:
        """Set closure on the exact open revision or return false without side effects."""
        with operation(self._db):
            return self._db.scalar(update(Record).where(
                Record.uid == binding_uid, Record.closed_at.is_(None),
            ).values(closed_at=closed_at).returning(Record.uid)) is not None

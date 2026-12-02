"""Persist and read the shared current Session projection in the caller's scope."""

from uuid import UUID

from sqlalchemy import case, func, insert, select
from sqlalchemy.orm import Session

from src.backend.domain.runtime_presence import RuntimeSessionPresence
from src.backend.domain.runtime_session import RuntimeFence
from src.backend.infrastructure.database.models.runtime_presence_records import RuntimeSessionPresenceRecord as Record
from src.backend.infrastructure.database.repositories._operations import operation


class SqlRuntimePresenceStore:
    """Share the worker-local PostgreSQL Session and avoid selecting private data by default."""

    def __init__(self, session: Session) -> None:
        """Retain the explicitly injected Session without opening a transaction."""
        self._db = session

    def current(
        self, session_uid: UUID, *, lock: bool, include_verifier: bool,
    ) -> RuntimeSessionPresence | None:
        """Read one projection; never join historical operation credentials."""
        query = select(
            Record.uid, Record.session_uid, Record.runtime_uid, Record.integration_uid,
            Record.authority_epoch, Record.fence_counter, Record.current_lease_expires_at,
            Record.sequence, Record.closed_intent_number,
        ).where(Record.session_uid == session_uid)
        if include_verifier:
            query = query.add_columns(case(
                (Record.current_lease_expires_at > func.clock_timestamp(), Record.execution_verifier),
                else_=None,
            ).label("execution_verifier"))
        if lock:
            query = query.with_for_update(of=Record)
        with operation(self._db):
            row = self._db.execute(query).mappings().one_or_none()
            if row is None:
                return None
            return RuntimeSessionPresence(
                row["uid"], row["session_uid"], row["runtime_uid"], row["integration_uid"],
                RuntimeFence(row["authority_epoch"], row["fence_counter"]), row["current_lease_expires_at"],
                row.get("execution_verifier"), sequence=row["sequence"], closed_intent_number=row["closed_intent_number"],
            )

    def add(self, presence: RuntimeSessionPresence) -> None:
        """Insert the exact new projection; do not repair or reassign another Session."""
        with operation(self._db):
            self._db.execute(insert(Record).values(
                uid=presence.uid, session_uid=presence.session_uid, runtime_uid=presence.runtime_uid,
                integration_uid=presence.integration_uid, authority_epoch=presence.fence.authority_epoch,
                fence_counter=presence.fence.counter, current_lease_expires_at=presence.current_lease_expires_at,
                execution_verifier=presence.execution_verifier, sequence=presence.sequence,
                closed_intent_number=presence.closed_intent_number,
            ))

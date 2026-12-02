"""Map application audit records to the append-only runtime table."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Text, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class OwnerAuditRecord(Base):
    """Store attributable events without arbitrary prose or secret material."""

    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint("actor IN ('owner','operator','unverified','runtime','machine')", name="valid_actor"),
        CheckConstraint(
            "(actor = 'owner' AND actor_uid IS NOT NULL) OR "
            "(actor = 'operator') OR (actor = 'unverified' AND actor_uid IS NULL)"
            " OR (actor = 'runtime' AND actor_uid IS NOT NULL AND runtime_uid IS NOT NULL "
            "AND actor_uid = runtime_uid AND session_uid IS NULL)"
            " OR (actor = 'machine' AND actor_uid IS NOT NULL AND machine_uid IS NOT NULL "
            "AND actor_uid = machine_uid AND session_uid IS NULL)",
            name="actor_attribution",
        ),
        CheckConstraint(
            "outcome IN ('admitted','succeeded','denied','failed','uncertain')",
            name="valid_outcome",
        ),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("pg_catalog.clock_timestamp()"),
    )
    kind: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    actor_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    target: Mapped[str] = mapped_column(Text)
    target_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    session_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    operation_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), index=True)
    outcome: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    runtime_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    authentication_key_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_certificate_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    association_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    runtime_session_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))

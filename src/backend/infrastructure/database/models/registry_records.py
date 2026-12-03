"""Map Registry identity and association history without creating schemas."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class AgentRecord(Base):
    """Globally scoped logical identity and independent lifecycle."""

    __tablename__ = "agents"
    __table_args__ = (CheckConstraint("status IN ('active','suspended','retired')", name="valid_status"),)
    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)


class RuntimeRecord(Base):
    """Independent execution responsibility with one immutable parent."""

    __tablename__ = "agent_runtimes"
    __table_args__ = (
        UniqueConstraint("uid", "agent_uid", name="uq_runtime_agent_binding"),
        CheckConstraint("status IN ('pending_enrollment','active','suspended','retired')", name="valid_status"),
        CheckConstraint("fence_counter >= 0", name="fence_counter"),
        CheckConstraint("(participation_mode = 'normal' AND participation_version = 0 AND participation_owner_operation_uid IS NULL AND participation_recovery_uid IS NULL AND participation_changed_at IS NULL) OR (participation_mode IN ('normal','draining') AND participation_version > 0 AND ((participation_owner_operation_uid IS NULL) <> (participation_recovery_uid IS NULL)) AND participation_changed_at IS NOT NULL)", name="participation_shape"),
    )
    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    fence_counter: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    participation_mode: Mapped[str] = mapped_column(Text, server_default="normal")
    participation_version: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    participation_owner_operation_uid: Mapped[UUID | None] = mapped_column(ForeignKey(
        "owner_grants.operation_uid", name="fk_runtime_participation_operation",
    ))
    participation_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    participation_recovery_uid: Mapped[UUID | None] = mapped_column(ForeignKey("runtime_recovery_receipts.uid", name="fk_runtime_participation_recovery"))
    agent_uid: Mapped[UUID] = mapped_column(ForeignKey("agents.uid"), index=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)


class MachineRecord(Base):
    """Registration metadata with no trust, network, or authenticated identifier."""

    __tablename__ = "machines"
    __table_args__ = (
        CheckConstraint("status IN ('active','suspended','retired')", name="valid_status"),
        CheckConstraint(
            "(status = 'retired' AND retired_at IS NOT NULL AND retired_at >= registered_at) OR "
            "(status <> 'retired' AND retired_at IS NULL)",
            name="valid_retirement",
        ),
    )
    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    operating_system: Mapped[str] = mapped_column(Text)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text)


class AssociationRecord(Base):
    """One origin and at most one irreversible closure per historical interval."""

    __tablename__ = "runtime_machine_associations"
    __table_args__ = (
        UniqueConstraint("uid", "runtime_uid", "machine_uid", name="uq_registry_association_binding"),
        UniqueConstraint("uid", "runtime_uid", name="uq_runtime_association_owner"),
        CheckConstraint(
            "(ended_at IS NULL AND close_reason IS NULL) OR "
            "(ended_at IS NOT NULL AND ended_at >= started_at AND close_reason IS NOT NULL "
            "AND close_reason IN ('explicit','reassigned','runtime_retired','machine_retired','recovery'))",
            name="valid_interval",
        ),
        Index("uq_registry_one_open_machine_per_runtime", "runtime_uid", unique=True,
              postgresql_where=text("ended_at IS NULL")),
    )
    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    runtime_uid: Mapped[UUID] = mapped_column(ForeignKey("agent_runtimes.uid"), index=True)
    machine_uid: Mapped[UUID] = mapped_column(ForeignKey("machines.uid"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    close_reason: Mapped[str | None] = mapped_column(Text)

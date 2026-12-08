"""Map administrative identities, public authority and append-only audit."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index,
    LargeBinary, Text, UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class MachineRecord(Base):
    """Store the one local Machine's independent UUID and display name."""

    __tablename__ = "machines"
    __table_args__ = (Index("uq_machines_single_local", text("(true)"), unique=True),)
    uid: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)


class NodeRecord(Base):
    """Store the one local Node with independently managed desired mode."""

    __tablename__ = "nodes"
    __table_args__ = (
        Index("uq_nodes_single_local", text("(true)"), unique=True),
        CheckConstraint("desired_mode IN ('ENABLED', 'SUSPENDED')", name="desired_mode"),
    )
    uid: Mapped[UUID] = mapped_column(primary_key=True)
    machine_uid: Mapped[UUID] = mapped_column(ForeignKey("machines.uid"))
    desired_mode: Mapped[str] = mapped_column(Text, server_default="ENABLED")


class AgentRecord(Base):
    """Retain a logical Agent independently of its working contexts."""

    __tablename__ = "agents"
    uid: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)


class AgentRuntimeRecord(Base):
    """Store Runtime administration and a reference to its own public credential."""

    __tablename__ = "agent_runtimes"
    __table_args__ = (
        CheckConstraint("lifecycle IN ('ENABLED', 'SUSPENDED', 'RETIRED')", name="lifecycle"),
        ForeignKeyConstraint(
            ("credential_ref", "uid"), ("runtime_credentials.uid", "runtime_credentials.runtime_uid"),
            name="fk_agent_runtimes_current_credential", use_alter=True,
        ),
    )
    uid: Mapped[UUID] = mapped_column(primary_key=True)
    agent_uid: Mapped[UUID] = mapped_column(ForeignKey("agents.uid"))
    node_uid: Mapped[UUID] = mapped_column(ForeignKey("nodes.uid"))
    name: Mapped[str] = mapped_column(Text)
    integration_key: Mapped[str] = mapped_column(Text)
    lifecycle: Mapped[str] = mapped_column(Text)
    credential_ref: Mapped[UUID | None]
    lifecycle_changed_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RuntimeCredentialRecord(Base):
    """Retain public Ed25519 authority and separately owned save/proof facts."""

    __tablename__ = "runtime_credentials"
    __table_args__ = (
        UniqueConstraint("uid", "runtime_uid", name="uq_runtime_credentials_uid_runtime_uid"),
        Index("uq_runtime_credentials_unrevoked", "runtime_uid", unique=True,
              postgresql_where=text("revoked_datetime IS NULL")),
    )
    uid: Mapped[UUID] = mapped_column(primary_key=True)
    runtime_uid: Mapped[UUID] = mapped_column(ForeignKey("agent_runtimes.uid"))
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    created_datetime: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    saved_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_proven_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdministrativeAuditRecord(Base):
    """Record safe, attributable facts within the administrative transaction."""

    __tablename__ = "administrative_audits"
    uid: Mapped[UUID] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    resource_uid: Mapped[UUID]
    created_datetime: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    detail: Mapped[str] = mapped_column(Text)

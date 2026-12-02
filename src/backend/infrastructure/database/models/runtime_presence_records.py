"""Map Runtime integration selection and the one current Session projection."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, LargeBinary, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class RuntimeIntegrationRecord(Base):
    """A public selection revision; only its closure timestamp may change."""

    __tablename__ = "runtime_integrations"
    __table_args__ = (
        UniqueConstraint("uid", "runtime_uid", name="uq_runtime_integration_binding"),
        UniqueConstraint("owner_operation_uid", name="uq_runtime_integration_owner_operation"),
        ForeignKeyConstraint(["runtime_uid", "agent_uid"], ["agent_runtimes.uid", "agent_runtimes.agent_uid"],
                             name="fk_runtime_integration_exact_agent"),
        CheckConstraint("closed_at IS NULL OR closed_at >= bound_at", name="interval"),
        CheckConstraint("protocol_profile_digest ~ '^[0-9a-f]{64}$' AND configuration_fingerprint ~ '^[0-9a-f]{64}$'",
                        name="digests"),
        CheckConstraint("octet_length(adapter_id) BETWEEN 1 AND 96 AND octet_length(adapter_version) BETWEEN 1 AND 96 "
                        "AND octet_length(context_id) BETWEEN 1 AND 256", name="fields"),
        Index("uq_runtime_integration_current", "runtime_uid", unique=True, postgresql_where=text("closed_at IS NULL")),
        Index("uq_runtime_context_current", "adapter_id", "environment_uid", "context_id",
              unique=True, postgresql_where=text("closed_at IS NULL")),
    )

    uid: Mapped[UUID] = mapped_column(primary_key=True)
    runtime_uid: Mapped[UUID]
    agent_uid: Mapped[UUID]
    adapter_id: Mapped[str] = mapped_column(Text)
    adapter_version: Mapped[str] = mapped_column(Text)
    protocol_profile_digest: Mapped[str] = mapped_column(Text)
    configuration_fingerprint: Mapped[str] = mapped_column(Text)
    environment_uid: Mapped[UUID]
    context_id: Mapped[str] = mapped_column(Text)
    owner_operation_uid: Mapped[UUID] = mapped_column(ForeignKey("owner_grants.operation_uid",
                                                                name="fk_runtime_integration_owner_operation"))
    bound_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RuntimeSessionPresenceRecord(Base):
    """The current lease of an existing Session, separate from its original receipt."""

    __tablename__ = "runtime_session_presence"
    __table_args__ = (
        UniqueConstraint("session_uid", name="uq_runtime_session_presence_session"),
        ForeignKeyConstraint(["session_uid", "runtime_uid", "authority_epoch", "fence_counter"],
                             ["runtime_sessions.uid", "runtime_sessions.runtime_uid",
                              "runtime_sessions.authority_epoch", "runtime_sessions.fence_counter"],
                             name="fk_runtime_presence_exact_session"),
        ForeignKeyConstraint(["integration_uid", "runtime_uid"], ["runtime_integrations.uid",
                                                                 "runtime_integrations.runtime_uid"],
                             name="fk_runtime_presence_exact_integration"),
        CheckConstraint("sequence >= 0 AND closed_intent_number >= sequence", name="counters"),
        CheckConstraint("execution_verifier IS NULL OR octet_length(execution_verifier) = 32", name="verifier"),
    )

    uid: Mapped[UUID] = mapped_column(primary_key=True)
    session_uid: Mapped[UUID]
    runtime_uid: Mapped[UUID]
    integration_uid: Mapped[UUID | None]
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    fence_counter: Mapped[int] = mapped_column(BigInteger)
    current_lease_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    execution_verifier: Mapped[bytes | None] = mapped_column(LargeBinary)
    sequence: Mapped[int] = mapped_column(BigInteger)
    closed_intent_number: Mapped[int] = mapped_column(BigInteger)

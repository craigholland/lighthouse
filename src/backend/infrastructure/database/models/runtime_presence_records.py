"""Map Runtime integration selection and the one current Session projection."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, LargeBinary, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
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
        UniqueConstraint("uid", "runtime_uid", "integration_uid", name="uq_runtime_presence_observation_scope"),
        CheckConstraint("observation_snapshot IS NULL OR (jsonb_typeof(observation_snapshot) = 'object' AND octet_length(observation_snapshot::text) <= 8192)", name="observation_bounds"),
        ForeignKeyConstraint(["session_uid", "runtime_uid", "authority_epoch", "fence_counter"],
                             ["runtime_sessions.uid", "runtime_sessions.runtime_uid",
                              "runtime_sessions.authority_epoch", "runtime_sessions.fence_counter"],
                             name="fk_runtime_presence_exact_session"),
        ForeignKeyConstraint(["integration_uid", "runtime_uid"], ["runtime_integrations.uid",
                                                                 "runtime_integrations.runtime_uid"],
                             name="fk_runtime_presence_exact_integration"),
        CheckConstraint("sequence >= 0 AND closed_intent_number >= sequence", name="counters"),
        *(CheckConstraint(
            f"{name} IS NULL OR (jsonb_typeof({name}) = 'object' AND octet_length({name}::text) <= 2048 "
            f"AND NOT jsonb_path_exists({name}, '$.**.nonce'::jsonpath))", name=f"{name}_bounds",
        ) for name in ("pending_intent", "closed_intent", "recovery_intent", "accepted_receipt")),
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

    pending_intent: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    closed_intent: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    recovery_intent: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    accepted_receipt: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    last_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observation_snapshot: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


class RuntimePresenceChallengeRecord(Base):
    """Retain raw public nonce bytes only in this disposable bounded cache."""

    __tablename__ = "runtime_presence_challenges"
    __table_args__ = (
        CheckConstraint("intent_number > 0 AND (recovery_number IS NULL OR recovery_number > 0)", name="numbers"),
        CheckConstraint("fingerprint ~ '^[0-9a-f]{64}$' AND octet_length(public_nonce) = 32 "
                        "AND octet_length(nonce_hash) = 32", name="material"),
        CheckConstraint("issued_at < expires_at AND expires_at <= issued_at + interval '60 seconds'", name="period"),
        Index("uq_runtime_presence_normal_proof", "presence_uid", "intent_number", unique=True,
              postgresql_where=text("recovery_number IS NULL")),
        Index("uq_runtime_presence_recovery_proof", "presence_uid", "intent_number", "recovery_number", unique=True,
              postgresql_where=text("recovery_number IS NOT NULL")),
        Index("ix_runtime_presence_proof_expiry", "expires_at"),
    )
    uid: Mapped[UUID] = mapped_column(primary_key=True)
    presence_uid: Mapped[UUID] = mapped_column(ForeignKey("runtime_session_presence.uid",
                                                          name="fk_runtime_presence_challenge_exact_presence"))
    intent_number: Mapped[int] = mapped_column(BigInteger)
    recovery_number: Mapped[int | None] = mapped_column(BigInteger)
    fingerprint: Mapped[str] = mapped_column(Text)
    nonce_hash: Mapped[bytes] = mapped_column(LargeBinary)
    public_nonce: Mapped[bytes] = mapped_column(LargeBinary)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RuntimePresenceAdmissionRecord(Base):
    """Bound durable issuance accounting to one global and registered-certificate rows."""

    __tablename__ = "runtime_presence_admission"
    __table_args__ = (
        UniqueConstraint("machine_certificate_uid", name="uq_runtime_presence_admission_certificate"),
        Index("uq_runtime_presence_admission_global", text("(machine_certificate_uid IS NULL)"), unique=True,
              postgresql_where=text("machine_certificate_uid IS NULL")),
        CheckConstraint("cardinality(accepted) <= 600 AND array_position(accepted, NULL) IS NULL", name="window"),
    )
    uid: Mapped[UUID] = mapped_column(primary_key=True)
    machine_certificate_uid: Mapped[UUID | None] = mapped_column(ForeignKey(
        "machine_certificates.uid", name="fk_runtime_presence_admission_certificate",
    ))
    accepted: Mapped[list[datetime]] = mapped_column(ARRAY(DateTime(timezone=True)))

class RuntimeObservationRecord(Base):
    """A bounded observation change of one exact Session and integration."""

    __tablename__ = "runtime_observations"
    __table_args__ = (
        ForeignKeyConstraint(["presence_uid", "runtime_uid", "integration_uid"],
            ["runtime_session_presence.uid", "runtime_session_presence.runtime_uid", "runtime_session_presence.integration_uid"],
            name="fk_runtime_observation_exact_scope"),
        CheckConstraint("jsonb_typeof(snapshot) = 'object' AND octet_length(snapshot::text) <= 8192", name="payload"),
        Index("ix_runtime_observation_retention", "runtime_uid", "recorded_at", "uid"),
    )
    uid: Mapped[UUID] = mapped_column(primary_key=True)
    presence_uid: Mapped[UUID]
    runtime_uid: Mapped[UUID]
    integration_uid: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    snapshot: Mapped[dict] = mapped_column(JSONB())

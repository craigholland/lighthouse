"""Map Pass 3 authority, lease and irreversible history rows."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKeyConstraint, Index, Integer, LargeBinary, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base

class RuntimeAuthenticationKeyRecord(Base):
    """Persist one independently issued public Runtime authentication key."""

    __tablename__ = "runtime_authentication_keys"
    __table_args__ = (
        ForeignKeyConstraint(
            ["runtime_uid"],
            ["agent_runtimes.uid"],
            name="fk_runtimeauthenticationkey_runtime_uid",
        ),
        UniqueConstraint("fingerprint", name="uq_runtimeauthenticationkey_1"),
        UniqueConstraint("uid", "runtime_uid", "authority_epoch", name="uq_runtimeauthenticationkey_2"),
        UniqueConstraint("uid", "runtime_uid", name="uq_runtime_key_owner"),
        CheckConstraint(
            "algorithm = 'ecdsa-p256-sha256' AND octet_length(public_spki) = 91 AND fingerprint ~ '^[0-9a-f]{64}$' "
            "AND authority_epoch > 0",
            name="profile",
        ),
        CheckConstraint(
            "state IN ('candidate','active','revoked') AND (state = 'revoked') = (revoked_at IS NOT NULL) AND (state "
            "<> 'active' OR (proven_at IS NOT NULL AND activated_at IS NOT NULL)) AND (proven_at IS NULL OR proven_at "
            ">= created_at) AND (activated_at IS NULL OR (proven_at IS NOT NULL AND activated_at >= proven_at)) AND "
            "(revoked_at IS NULL OR revoked_at >= created_at)",
            name="lifecycle",
        ),
        Index("uq_runtime_one_active_key", "runtime_uid", unique=True, postgresql_where=text("state = 'active'")),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    runtime_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    public_spki: Mapped[bytes] = mapped_column(LargeBinary)
    fingerprint: Mapped[str] = mapped_column(Text)
    algorithm: Mapped[str] = mapped_column(Text)
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    state: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    proven_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MachineCertificateRecord(Base):
    """Map verified public leaf evidence to one stable Machine."""

    __tablename__ = "machine_certificates"
    __table_args__ = (
        ForeignKeyConstraint(
            ["machine_uid"],
            ["machines.uid"],
            name="fk_machinecertificate_machine_uid",
        ),
        UniqueConstraint("fingerprint", name="uq_machinecertificate_1"),
        UniqueConstraint("issuer_fingerprint", "serial", name="uq_machinecertificate_2"),
        UniqueConstraint("uid", "machine_uid", "authority_epoch", name="uq_machinecertificate_3"),
        CheckConstraint(
            "fingerprint ~ '^[0-9a-f]{64}$' AND issuer_fingerprint ~ '^[0-9a-f]{64}$' AND public_key_fingerprint ~ "
            "'^[0-9a-f]{64}$' AND serial ~ '^[1-9a-f][0-9a-f]{0,39}$' AND authority_epoch > 0 AND not_after > "
            "not_before",
            name="profile",
        ),
        CheckConstraint(
            "state IN ('registered','active','revoked') AND (state = 'revoked') = (revoked_at IS NOT NULL) AND (state "
            "<> 'active' OR (observed_at IS NOT NULL AND activated_at IS NOT NULL)) AND (observed_at IS NULL OR "
            "observed_at >= registered_at) AND (activated_at IS NULL OR activated_at >= registered_at) AND "
            "(revoked_at IS NULL OR revoked_at >= registered_at) AND (network_revocation_observed_at IS NULL OR "
            "(revoked_at IS NOT NULL AND network_revocation_observed_at >= revoked_at))",
            name="lifecycle",
        ),
        Index("ix_machine_certificates_machine", "machine_uid"),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    machine_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    fingerprint: Mapped[str] = mapped_column(Text)
    issuer_fingerprint: Mapped[str] = mapped_column(Text)
    public_key_fingerprint: Mapped[str] = mapped_column(Text)
    serial: Mapped[str] = mapped_column(Text)
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    state: Mapped[str] = mapped_column(Text)
    not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    not_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    network_revocation_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RuntimeKeyTransitionRecord(Base):
    """Keep migration destinations outside the open association slot until activation."""

    __tablename__ = "runtime_key_transitions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["runtime_uid"],
            ["agent_runtimes.uid"],
            name="fk_runtimekeytransition_runtime_uid",
        ),
        ForeignKeyConstraint(
            ["source_key_uid","runtime_uid"],
            ["runtime_authentication_keys.uid","runtime_authentication_keys.runtime_uid"],
            name="fk_runtimekeytransition_source_key_uid",
        ),
        ForeignKeyConstraint(
            ["source_association_uid","runtime_uid"],
            ["runtime_machine_associations.uid","runtime_machine_associations.runtime_uid"],
            name="fk_runtimekeytransition_source_association_uid",
        ),
        ForeignKeyConstraint(
            ["candidate_key_uid","runtime_uid","authority_epoch"],
            ["runtime_authentication_keys.uid","runtime_authentication_keys.runtime_uid","runtime_authentication_keys.authority_epoch"],
            name="fk_runtimekeytransition_candidate_key_uid",
        ),
        ForeignKeyConstraint(
            ["result_association_uid","runtime_uid","machine_uid"],
            ["runtime_machine_associations.uid","runtime_machine_associations.runtime_uid","runtime_machine_associations.machine_uid"],
            name="fk_runtimekeytransition_result_association_uid",
        ),
        ForeignKeyConstraint(
            ["machine_certificate_uid","machine_uid","authority_epoch"],
            ["machine_certificates.uid","machine_certificates.machine_uid","machine_certificates.authority_epoch"],
            name="fk_runtimekeytransition_exact_certificate",
        ),
        CheckConstraint(
            "kind IN ('rotate','migrate','force_migrate') AND length(reason) BETWEEN 1 AND 512 AND authority_epoch > "
            "0 AND expires_at > created_at AND expires_at <= created_at + interval '15 minutes'",
            name="profile",
        ),
        CheckConstraint(
            "(source_key_uid IS NULL) = (source_key_state IS NULL) AND "
            "(source_association_uid IS NULL) = (source_association_open IS NULL) AND "
            "(source_key_state IS NULL OR source_key_state IN ('active','revoked')) AND "
            "(kind = 'force_migrate' OR (source_key_state IS NOT DISTINCT FROM 'active' "
            "AND source_association_open IS TRUE))",
            name="source",
        ),
        CheckConstraint(
            "state IN ('prepared','proven','activated','cancelled','expired') AND (state IN "
            "('activated','cancelled','expired')) = (finished_at IS NOT NULL) AND (state NOT IN "
            "('proven','activated') OR (candidate_key_uid IS NOT NULL AND proven_at IS NOT NULL)) AND (state = "
            "'activated') = (result_association_uid IS NOT NULL)",
            name="lifecycle",
        ),
        Index("uq_runtime_open_key_transition", "runtime_uid", unique=True, postgresql_where=text("finished_at IS NULL")),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    runtime_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    source_key_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    source_key_state: Mapped[str | None] = mapped_column(Text)
    source_association_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    source_association_open: Mapped[bool | None] = mapped_column(Boolean)
    machine_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_certificate_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    candidate_key_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    proven_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_association_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))


class EnrollmentAuthorizationRecord(Base):
    """Bind a one-time hashed credential to exact pending enrollment or transition."""

    __tablename__ = "enrollment_authorizations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["runtime_uid"],
            ["agent_runtimes.uid"],
            name="fk_enrollmentauthorization_runtime_uid",
        ),
        ForeignKeyConstraint(
            ["association_uid"],
            ["runtime_machine_associations.uid"],
            name="fk_enrollmentauthorization_association_uid",
        ),
        ForeignKeyConstraint(
            ["transition_uid"],
            ["runtime_key_transitions.uid"],
            name="fk_enrollmentauthorization_transition_uid",
        ),
        ForeignKeyConstraint(
            ["machine_certificate_uid","machine_uid","authority_epoch"],
            ["machine_certificates.uid","machine_certificates.machine_uid","machine_certificates.authority_epoch"],
            name="fk_enrollmentauthorization_exact_certificate",
        ),
        UniqueConstraint("verifier", name="uq_enrollmentauthorization_1"),
        UniqueConstraint("owner_operation_uid", name="uq_enrollmentauthorization_2"),
        CheckConstraint(
            "authority_epoch > 0 AND octet_length(verifier) = 32 AND (purpose = 'initial' AND transition_uid IS NULL "
            "AND association_uid IS NOT NULL OR purpose = 'transition' AND transition_uid IS NOT NULL) AND expires_at "
            "> issued_at AND expires_at <= issued_at + interval '15 minutes' AND (consumed_at IS NULL OR consumed_at "
            "BETWEEN issued_at AND expires_at) AND (revoked_at IS NULL OR revoked_at >= issued_at)",
            name="profile",
        ),
        Index("uq_runtime_unused_enrollment", "runtime_uid", "purpose", unique=True, postgresql_where=text("consumed_at IS NULL AND revoked_at IS NULL")),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    runtime_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_certificate_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    association_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    transition_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    owner_operation_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    purpose: Mapped[str] = mapped_column(Text)
    verifier: Mapped[bytes] = mapped_column(LargeBinary)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RuntimeAuthenticationOperationRecord(Base):
    """Keep immutable proposals and bounded authenticated recovery receipts."""

    __tablename__ = "runtime_authentication_operations"
    __table_args__ = (
        ForeignKeyConstraint(["integration_uid", "runtime_uid"], ["runtime_integrations.uid", "runtime_integrations.runtime_uid"],
                             name="fk_runtime_operation_exact_integration"),
        CheckConstraint("integration_uid IS NULL OR purpose IN ('session_create','session_replace')",
                        name="session_integration"),
        ForeignKeyConstraint(
            ["original_challenge_uid", "uid"],
            ["runtime_authentication_challenges.uid", "runtime_authentication_challenges.operation_uid"],
            name="fk_runtime_operation_original_challenge", use_alter=True,
        ),
        ForeignKeyConstraint(
            ["result_session_uid", "uid"], ["runtime_sessions.uid", "runtime_sessions.operation_uid"],
            name="fk_runtime_operation_original_result", use_alter=True,
        ),
        ForeignKeyConstraint(
            ["authorization_uid"],
            ["enrollment_authorizations.uid"],
            name="fk_runtimeauthenticationoperation_authorization_uid",
        ),
        ForeignKeyConstraint(
            ["approved_owner_session_uid"],
            ["owner_sessions.uid"],
            name="fk_runtimeauthenticationoperation_approved_owner_session_uid",
        ),
        ForeignKeyConstraint(
            ["approved_owner_grant_uid"],
            ["owner_grants.uid"],
            name="fk_runtimeauthenticationoperation_approved_owner_grant_uid",
        ),
        ForeignKeyConstraint(
            ["authentication_key_uid","runtime_uid","authority_epoch"],
            ["runtime_authentication_keys.uid","runtime_authentication_keys.runtime_uid","runtime_authentication_keys.authority_epoch"],
            name="fk_runtimeauthenticationoperation_exact_key",
        ),
        ForeignKeyConstraint(
            ["machine_certificate_uid","machine_uid","authority_epoch"],
            ["machine_certificates.uid","machine_certificates.machine_uid","machine_certificates.authority_epoch"],
            name="fk_runtimeauthenticationoperation_exact_certificate",
        ),
        ForeignKeyConstraint(
            ["association_uid","runtime_uid","machine_uid"],
            ["runtime_machine_associations.uid","runtime_machine_associations.runtime_uid","runtime_machine_associations.machine_uid"],
            name="fk_runtimeauthenticationoperation_exact_association",
        ),
        UniqueConstraint("execution_verifier", name="uq_runtimeauthenticationoperation_1"),
        UniqueConstraint("proposed_session_uid", name="uq_runtimeauthenticationoperation_2"),
        UniqueConstraint("uid", "runtime_uid", "authority_epoch", "authentication_key_uid", "machine_uid", "machine_certificate_uid", name="uq_runtimeauthenticationoperation_3"),
        UniqueConstraint("uid", "runtime_uid", "authority_epoch", "authentication_key_uid", "machine_uid", "machine_certificate_uid", "association_uid", "proposed_session_uid", "proposed_counter", name="uq_runtimeauthenticationoperation_4"),
        CheckConstraint(
            "purpose IN ('enrollment','transition','session_create','session_replace') AND authority_epoch > 0 AND "
            "proposal_expires_at >= created_at AND recovery_expires_at > created_at AND recovery_expires_at <= "
            "created_at + interval '24 hours'",
            name="profile",
        ),
        CheckConstraint(
            "((purpose IN ('session_create','session_replace') AND ("
            "(execution_verifier IS NOT NULL AND octet_length(execution_verifier) = 32) OR "
            "(execution_verifier IS NULL AND outcome IS NOT NULL AND resolved_at IS NOT NULL)) "
            "AND association_uid IS NOT NULL AND authorization_uid IS NULL AND "
            "expected_counter IS NOT NULL AND expected_counter >= 0 AND proposed_counter IS NOT NULL AND "
            "proposed_counter = expected_counter + 1 AND proposed_session_uid IS NOT NULL) OR (purpose IN "
            "('enrollment','transition') AND authorization_uid IS NOT NULL AND execution_verifier IS NULL AND "
            "expected_session_uid IS NULL AND expected_counter IS NULL AND proposed_counter IS NULL AND "
            "proposed_session_uid IS NULL)) AND (expected_session_uid IS NULL) = (expected_session_lease_expires_at "
            "IS NULL)",
            name="proposal",
        ),
        CheckConstraint(
            "(approved_owner_session_uid IS NULL) = (approved_owner_grant_uid IS NULL) AND "
            "(approved_owner_session_uid IS NULL) = (approval_expires_at IS NULL) AND (approved_owner_session_uid IS "
            "NULL OR purpose = 'session_replace') AND (outcome IS NULL) = (resolved_at IS NULL) AND (outcome IS NULL "
            "OR outcome IN ('committed','stale','expired','revoked')) AND (result_session_uid IS NOT NULL) = "
            "COALESCE(outcome = 'committed' AND proposed_session_uid IS NOT NULL,false) AND (result_session_uid IS "
            "NULL OR result_session_uid = proposed_session_uid)",
            name="receipt",
        ),
        Index("ix_runtime_operations_runtime", "runtime_uid"),
        Index("ix_runtime_operations_retention", "recovery_expires_at", "uid",
              postgresql_where=text("execution_verifier IS NOT NULL")),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    runtime_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    authentication_key_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_certificate_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    association_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    authorization_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    purpose: Mapped[str] = mapped_column(Text)
    integration_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    execution_verifier: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    proposal_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recovery_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expected_session_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    expected_session_lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expected_counter: Mapped[int | None] = mapped_column(BigInteger)
    proposed_session_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    proposed_counter: Mapped[int | None] = mapped_column(BigInteger)
    original_challenge_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_owner_session_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    approved_owner_grant_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    approval_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_session_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))


class RuntimeAuthenticationChallengeRecord(Base):
    """Persist an exact challenge binding and hash-only one-use nonce."""

    __tablename__ = "runtime_authentication_challenges"
    __table_args__ = (
        UniqueConstraint("uid", "operation_uid", name="uq_runtime_challenge_original_binding"),
        ForeignKeyConstraint(
            ["operation_uid"],
            ["runtime_authentication_operations.uid"],
            name="fk_runtimeauthenticationchallenge_operation_uid",
        ),
        ForeignKeyConstraint(
            ["authentication_key_uid","runtime_uid","authority_epoch"],
            ["runtime_authentication_keys.uid","runtime_authentication_keys.runtime_uid","runtime_authentication_keys.authority_epoch"],
            name="fk_runtimeauthenticationchallenge_exact_key",
        ),
        ForeignKeyConstraint(
            ["machine_certificate_uid","machine_uid","authority_epoch"],
            ["machine_certificates.uid","machine_certificates.machine_uid","machine_certificates.authority_epoch"],
            name="fk_runtimeauthenticationchallenge_exact_certificate",
        ),
        ForeignKeyConstraint(
            ["association_uid","runtime_uid","machine_uid"],
            ["runtime_machine_associations.uid","runtime_machine_associations.runtime_uid","runtime_machine_associations.machine_uid"],
            name="fk_runtimeauthenticationchallenge_exact_association",
        ),
        ForeignKeyConstraint(
            ["operation_uid","runtime_uid","authority_epoch","authentication_key_uid","machine_uid","machine_certificate_uid"],
            ["runtime_authentication_operations.uid","runtime_authentication_operations.runtime_uid","runtime_authentication_operations.authority_epoch","runtime_authentication_operations.authentication_key_uid","runtime_authentication_operations.machine_uid","runtime_authentication_operations.machine_certificate_uid"],
            name="fk_runtimeauthenticationchallenge_exact_operation",
        ),
        UniqueConstraint("nonce_verifier", name="uq_runtimeauthenticationchallenge_1"),
        CheckConstraint(
            "purpose IN "
            "('enrollment_complete','transition_proof','session_create','session_replacement_proposal','session_repla"
            "ce','operation_recovery','session_inspect') AND authority_epoch > 0 AND ((nonce_verifier IS NOT NULL AND octet_length(nonce_verifier)=32) OR (nonce_verifier IS NULL AND (consumed_at IS NOT NULL OR invalidated_at IS NOT NULL))) "
            "AND expires_at > issued_at AND expires_at <= issued_at + interval '60 seconds' AND (consumed_at IS NULL "
            "OR consumed_at >= issued_at AND consumed_at < expires_at) AND (invalidated_at IS NULL OR invalidated_at "
            ">= issued_at) AND (consumed_at IS NULL OR invalidated_at IS NULL)",
            name="profile",
        ),
        Index("ix_runtime_challenges_operation", "operation_uid"),
        Index("ix_runtime_challenges_retention", "expires_at", "uid",
              postgresql_where=text("nonce_verifier IS NOT NULL")),
        Index("ix_runtime_challenges_admission", "machine_certificate_uid", "issued_at"),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    runtime_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    authentication_key_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_certificate_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    association_uid: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True))
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    operation_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    purpose: Mapped[str] = mapped_column(Text)
    nonce_verifier: Mapped[bytes | None] = mapped_column(LargeBinary)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RuntimeSessionRecord(Base):
    """Record a fenced lease with the exact original authority tuple."""

    __tablename__ = "runtime_sessions"
    __table_args__ = (
        UniqueConstraint("uid", "operation_uid", name="uq_runtime_session_original_binding"),
        UniqueConstraint("uid", "runtime_uid", "authority_epoch", "fence_counter",
                         name="uq_runtime_session_presence_binding"),
        ForeignKeyConstraint(
            ["operation_uid"],
            ["runtime_authentication_operations.uid"],
            name="fk_runtimesession_operation_uid",
        ),
        ForeignKeyConstraint(
            ["authentication_key_uid","runtime_uid","authority_epoch"],
            ["runtime_authentication_keys.uid","runtime_authentication_keys.runtime_uid","runtime_authentication_keys.authority_epoch"],
            name="fk_runtimesession_exact_key",
        ),
        ForeignKeyConstraint(
            ["machine_certificate_uid","machine_uid","authority_epoch"],
            ["machine_certificates.uid","machine_certificates.machine_uid","machine_certificates.authority_epoch"],
            name="fk_runtimesession_exact_certificate",
        ),
        ForeignKeyConstraint(
            ["association_uid","runtime_uid","machine_uid"],
            ["runtime_machine_associations.uid","runtime_machine_associations.runtime_uid","runtime_machine_associations.machine_uid"],
            name="fk_runtimesession_exact_association",
        ),
        ForeignKeyConstraint(
            ["operation_uid","runtime_uid","authority_epoch","authentication_key_uid","machine_uid","machine_certificate_uid","association_uid","uid","fence_counter"],
            ["runtime_authentication_operations.uid","runtime_authentication_operations.runtime_uid","runtime_authentication_operations.authority_epoch","runtime_authentication_operations.authentication_key_uid","runtime_authentication_operations.machine_uid","runtime_authentication_operations.machine_certificate_uid","runtime_authentication_operations.association_uid","runtime_authentication_operations.proposed_session_uid","runtime_authentication_operations.proposed_counter"],
            name="fk_runtimesession_exact_operation",
        ),
        UniqueConstraint("operation_uid", name="uq_runtimesession_1"),
        UniqueConstraint("runtime_uid", "authority_epoch", "fence_counter", name="uq_runtimesession_2"),
        CheckConstraint(
            "authority_epoch > 0 AND fence_counter > 0 AND lease_expires_at = created_at + interval '60 seconds' AND "
            "(terminated_at IS NULL) = (termination_reason IS NULL) AND (terminated_at IS NULL OR terminated_at >= "
            "created_at)",
            name="lease",
        ),
        Index("uq_runtime_one_open_session", "runtime_uid", unique=True, postgresql_where=text("terminated_at IS NULL")),
        Index("ix_runtime_sessions_certificate", "machine_certificate_uid"),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    runtime_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    authentication_key_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    machine_certificate_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    association_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    operation_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    fence_counter: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    terminated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    termination_reason: Mapped[str | None] = mapped_column(Text)


class RuntimeCredentialRetirementRecord(Base):
    """Preserve cumulative deny evidence, including credentials absent from a backup."""

    __tablename__ = "runtime_credential_retirements"
    __table_args__ = (
        UniqueConstraint("kind", "fingerprint", name="uq_runtimecredentialretirement_1"),
        CheckConstraint(
            "kind IN ('runtime_key','machine_certificate','machine_public_key','machine_issuer_serial') AND fingerprint ~ '^[0-9a-f]{64}$' AND source_epoch > 0 "
            "AND reason IN ('owner_recovery','database_restore')",
            name="profile",
        ),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(Text)
    source_operation_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    source_epoch: Mapped[int] = mapped_column(BigInteger)
    retired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(Text)

class RuntimeRecoveryRecord(Base):
    """Retain only the audit digest and measurement of one completed recovery."""

    __tablename__ = "runtime_recovery_receipts"
    __table_args__ = (
        ForeignKeyConstraint(["uid"],["owner_operator_operations.uid"],name="fk_runtime_recovery_operator"),
        CheckConstraint("inventory_digest ~ '^[0-9a-f]{64}$' AND authority_epoch > 1 AND missing_records >= 0",
                        name="profile"),
        CheckConstraint("jsonb_typeof(pass4_gaps) = 'object' AND octet_length(pass4_gaps::text) <= 4194304",name="pass4_gaps"),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True),primary_key=True)
    installation_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    source_operation_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    inventory_digest: Mapped[str] = mapped_column(Text)
    authority_epoch: Mapped[int] = mapped_column(BigInteger,unique=True)
    recovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    missing_records: Mapped[int] = mapped_column(Integer)
    pass4_gaps: Mapped[dict] = mapped_column(JSONB(),server_default=text("'{}'::jsonb"))

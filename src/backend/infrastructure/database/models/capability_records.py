"""Map the capability aggregate and immutable ledger tables for repositories."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from src.backend.infrastructure.database.sqlalchemy.base import Base


def capability_tables(metadata: sa.MetaData) -> tuple[sa.Table, sa.Table, sa.Table]:
    """Define the durable capability aggregate and two append-only ledgers."""
    manifest = sa.Table(
        "capability_manifests", metadata,
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("agent_uid", sa.Uuid(), sa.ForeignKey("agents.uid"), nullable=False),
        sa.Column("runtime_uid", sa.Uuid()),
        sa.Column("revision_uid", sa.Uuid()),
        sa.Column("high_water", sa.BigInteger(), nullable=False),
        sa.Column("confirmed_epoch", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(("runtime_uid", "agent_uid"), ("agent_runtimes.uid", "agent_runtimes.agent_uid"), name="fk_cap_manifest_runtime_parent"),
        sa.ForeignKeyConstraint(("revision_uid", "uid", "high_water"), ("capability_manifest_revisions.uid", "capability_manifest_revisions.manifest_uid", "capability_manifest_revisions.ordinal"), name="fk_cap_manifest_exact_head", use_alter=True),
        sa.CheckConstraint("(revision_uid IS NULL AND high_water = 0 AND confirmed_epoch = 0) OR (revision_uid IS NOT NULL AND high_water > 0 AND confirmed_epoch > 0)", name=sa.schema.conv("ck_capability_manifests_head")),
    )
    revision = sa.Table(
        "capability_manifest_revisions", metadata,
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("manifest_uid", sa.Uuid(), sa.ForeignKey("capability_manifests.uid"), nullable=False),
        sa.Column("ordinal", sa.BigInteger(), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.Column("digest", sa.LargeBinary(), nullable=False),
        sa.Column("owner_uid", sa.Uuid(), sa.ForeignKey("owners.uid"), nullable=False),
        sa.Column("owner_operation_uid", sa.Uuid(), sa.ForeignKey("owner_grants.operation_uid"), nullable=False),
        sa.Column("accepting_epoch", sa.BigInteger(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("uid", "manifest_uid", name="uq_cap_revision_manifest"),
        sa.UniqueConstraint("uid", "manifest_uid", "ordinal", name="uq_cap_revision_exact_head"),
        sa.UniqueConstraint("manifest_uid", "ordinal", name="uq_cap_revision_ordinal"),
        sa.UniqueConstraint("owner_operation_uid", name="uq_cap_revision_operation"),
        sa.CheckConstraint("ordinal > 0 AND accepting_epoch > 0 AND octet_length(digest) = 32 AND jsonb_typeof(document) = 'object' AND octet_length(document::text) <= 16384", name=sa.schema.conv("ck_capability_manifest_revisions_shape")),
    )
    verification = sa.Table(
        "capability_verifications", metadata,
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("manifest_uid", sa.Uuid(), nullable=False),
        sa.Column("revision_uid", sa.Uuid(), nullable=False),
        sa.Column("capability", sa.Text(), nullable=False),
        sa.Column("claim_kind", sa.Text(), nullable=False),
        sa.Column("profile", sa.Text(), nullable=False),
        sa.Column("criterion_digest", sa.LargeBinary(), nullable=False),
        sa.Column("scope_digest", sa.LargeBinary(), nullable=False),
        sa.Column("record_kind", sa.Text(), nullable=False),
        sa.Column("previous_uid", sa.Uuid()),
        sa.Column("owner_uid", sa.Uuid(), sa.ForeignKey("owners.uid"), nullable=False),
        sa.Column("owner_operation_uid", sa.Uuid(), sa.ForeignKey("owner_grants.operation_uid"), nullable=False),
        sa.Column("accepting_epoch", sa.BigInteger(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", sa.Text()),
        sa.Column("report", JSONB(none_as_null=True)),
        sa.Column("tested_at", sa.DateTime(timezone=True)),
        sa.Column("withdrawal_reason", sa.Text()),
        sa.ForeignKeyConstraint(("revision_uid", "manifest_uid"), ("capability_manifest_revisions.uid", "capability_manifest_revisions.manifest_uid"), name="fk_cap_result_exact_revision"),
        sa.ForeignKeyConstraint(("previous_uid", "revision_uid", "capability", "claim_kind", "profile", "criterion_digest", "scope_digest"),
            ("capability_verifications.uid", "capability_verifications.revision_uid", "capability_verifications.capability",
             "capability_verifications.claim_kind", "capability_verifications.profile", "capability_verifications.criterion_digest", "capability_verifications.scope_digest"), name="fk_cap_result_exact_predecessor"),
        sa.UniqueConstraint("uid", "revision_uid", "capability", "claim_kind", "profile", "criterion_digest", "scope_digest", name="uq_cap_result_exact_chain"),
        sa.UniqueConstraint("previous_uid", name="uq_cap_result_successor"),
        sa.UniqueConstraint("owner_operation_uid", name="uq_cap_result_operation"),
        sa.CheckConstraint("length(capability) BETWEEN 1 AND 64 AND claim_kind IN ('integration','agent') AND profile IN ('manifest_structure_v1','adapter_conformance_v1','environment_snapshot_v1','agent_demonstration_v1') AND octet_length(criterion_digest) = 32 AND octet_length(scope_digest) = 32 AND accepting_epoch > 0 AND (previous_uid IS NULL OR previous_uid <> uid)", name=sa.schema.conv("ck_capability_verifications_scope")),
        sa.CheckConstraint("(record_kind = 'accepted_result' AND outcome IS NOT NULL AND outcome IN ('passed','failed','unsupported','inconclusive') AND tested_at IS NOT NULL AND tested_at <= recorded_at AND report IS NOT NULL AND jsonb_typeof(report) = 'object' AND octet_length(report::text) <= 16384 AND withdrawal_reason IS NULL) OR (record_kind = 'acceptance_withdrawal' AND previous_uid IS NOT NULL AND outcome IS NULL AND tested_at IS NULL AND report IS NULL AND withdrawal_reason IS NOT NULL AND length(withdrawal_reason) BETWEEN 1 AND 240)", name=sa.schema.conv("ck_capability_verifications_record_shape")),
    )
    sa.Index("uq_cap_manifest_agent", manifest.c.agent_uid, unique=True, postgresql_where=manifest.c.runtime_uid.is_(None))
    sa.Index("uq_cap_manifest_runtime", manifest.c.runtime_uid, unique=True, postgresql_where=manifest.c.runtime_uid.is_not(None))
    sa.Index("uq_cap_result_chain_root", verification.c.revision_uid, verification.c.capability, verification.c.claim_kind,
             verification.c.profile, verification.c.criterion_digest, verification.c.scope_digest,
             unique=True, postgresql_where=verification.c.previous_uid.is_(None))
    return manifest, revision, verification

CAPABILITY_MANIFESTS, CAPABILITY_REVISIONS, CAPABILITY_VERIFICATIONS = capability_tables(Base.metadata)

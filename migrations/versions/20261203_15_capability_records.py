"""Store scope-bound immutable capability declarations and verification history."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261203_15"
down_revision = "20261203_14"
branch_labels = depends_on = None


def capability_tables(metadata: sa.MetaData) -> tuple[sa.Table, sa.Table, sa.Table]:
    """Define the durable capability aggregate and two append-only ledgers."""
    manifest = sa.Table(
        "capability_manifests", metadata,
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("agent_uid", sa.Uuid(), sa.ForeignKey("public.agents.uid"), nullable=False),
        sa.Column("runtime_uid", sa.Uuid()),
        sa.Column("revision_uid", sa.Uuid()),
        sa.Column("high_water", sa.BigInteger(), nullable=False),
        sa.Column("confirmed_epoch", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(("runtime_uid", "agent_uid"), ("public.agent_runtimes.uid", "public.agent_runtimes.agent_uid"), name="fk_cap_manifest_runtime_parent"),
        sa.ForeignKeyConstraint(("revision_uid", "uid", "high_water"), ("public.capability_manifest_revisions.uid", "public.capability_manifest_revisions.manifest_uid", "public.capability_manifest_revisions.ordinal"), name="fk_cap_manifest_exact_head", use_alter=True),
        sa.CheckConstraint("(revision_uid IS NULL AND high_water = 0 AND confirmed_epoch = 0) OR (revision_uid IS NOT NULL AND high_water > 0 AND confirmed_epoch > 0)", name="ck_capability_manifests_head"),
        schema="public",
    )
    revision = sa.Table(
        "capability_manifest_revisions", metadata,
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("manifest_uid", sa.Uuid(), sa.ForeignKey("public.capability_manifests.uid"), nullable=False),
        sa.Column("ordinal", sa.BigInteger(), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.Column("digest", sa.LargeBinary(), nullable=False),
        sa.Column("owner_uid", sa.Uuid(), sa.ForeignKey("public.owners.uid"), nullable=False),
        sa.Column("owner_operation_uid", sa.Uuid(), sa.ForeignKey("public.owner_grants.operation_uid"), nullable=False),
        sa.Column("accepting_epoch", sa.BigInteger(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("uid", "manifest_uid", name="uq_cap_revision_manifest"),
        sa.UniqueConstraint("uid", "manifest_uid", "ordinal", name="uq_cap_revision_exact_head"),
        sa.UniqueConstraint("manifest_uid", "ordinal", name="uq_cap_revision_ordinal"),
        sa.UniqueConstraint("owner_operation_uid", name="uq_cap_revision_operation"),
        sa.CheckConstraint("ordinal > 0 AND accepting_epoch > 0 AND octet_length(digest) = 32 AND jsonb_typeof(document) = 'object' AND octet_length(document::text) <= 16384", name="ck_capability_manifest_revisions_shape"),
        schema="public",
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
        sa.Column("owner_uid", sa.Uuid(), sa.ForeignKey("public.owners.uid"), nullable=False),
        sa.Column("owner_operation_uid", sa.Uuid(), sa.ForeignKey("public.owner_grants.operation_uid"), nullable=False),
        sa.Column("accepting_epoch", sa.BigInteger(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", sa.Text()),
        sa.Column("report", JSONB(none_as_null=True)),
        sa.Column("tested_at", sa.DateTime(timezone=True)),
        sa.Column("withdrawal_reason", sa.Text()),
        sa.ForeignKeyConstraint(("revision_uid", "manifest_uid"), ("public.capability_manifest_revisions.uid", "public.capability_manifest_revisions.manifest_uid"), name="fk_cap_result_exact_revision"),
        sa.ForeignKeyConstraint(("previous_uid", "revision_uid", "capability", "claim_kind", "profile", "criterion_digest", "scope_digest"),
            ("public.capability_verifications.uid", "public.capability_verifications.revision_uid", "public.capability_verifications.capability",
             "public.capability_verifications.claim_kind", "public.capability_verifications.profile", "public.capability_verifications.criterion_digest", "public.capability_verifications.scope_digest"), name="fk_cap_result_exact_predecessor"),
        sa.UniqueConstraint("uid", "revision_uid", "capability", "claim_kind", "profile", "criterion_digest", "scope_digest", name="uq_cap_result_exact_chain"),
        sa.UniqueConstraint("previous_uid", name="uq_cap_result_successor"),
        sa.UniqueConstraint("owner_operation_uid", name="uq_cap_result_operation"),
        sa.CheckConstraint("length(capability) BETWEEN 1 AND 64 AND claim_kind IN ('integration','agent') AND profile IN ('manifest_structure_v1','adapter_conformance_v1','environment_snapshot_v1','agent_demonstration_v1') AND octet_length(criterion_digest) = 32 AND octet_length(scope_digest) = 32 AND accepting_epoch > 0 AND (previous_uid IS NULL OR previous_uid <> uid)", name="ck_capability_verifications_scope"),
        sa.CheckConstraint("(record_kind = 'accepted_result' AND outcome IS NOT NULL AND outcome IN ('passed','failed','unsupported','inconclusive') AND tested_at IS NOT NULL AND tested_at <= recorded_at AND report IS NOT NULL AND jsonb_typeof(report) = 'object' AND octet_length(report::text) <= 16384 AND withdrawal_reason IS NULL) OR (record_kind = 'acceptance_withdrawal' AND previous_uid IS NOT NULL AND outcome IS NULL AND tested_at IS NULL AND report IS NULL AND withdrawal_reason IS NOT NULL AND length(withdrawal_reason) BETWEEN 1 AND 240)", name="ck_capability_verifications_record_shape"),
        schema="public",
    )
    sa.Index("uq_cap_manifest_agent", manifest.c.agent_uid, unique=True, postgresql_where=manifest.c.runtime_uid.is_(None))
    sa.Index("uq_cap_manifest_runtime", manifest.c.runtime_uid, unique=True, postgresql_where=manifest.c.runtime_uid.is_not(None))
    sa.Index("uq_cap_result_chain_root", verification.c.revision_uid, verification.c.capability, verification.c.claim_kind,
             verification.c.profile, verification.c.criterion_digest, verification.c.scope_digest,
             unique=True, postgresql_where=verification.c.previous_uid.is_(None))
    return manifest, revision, verification

def upgrade() -> None:
    """Create independent ledgers; initially grant read-only application access."""
    tables = capability_tables(sa.MetaData())
    # Resolve only the frozen FK columns from earlier revisions. Do not
    # reflect live schema or import the application's mutable metadata.
    metadata = tables[0].metadata
    for name, columns in (("agents", ("uid",)), ("agent_runtimes", ("uid", "agent_uid")),
                          ("owners", ("uid",)), ("owner_grants", ("operation_uid",))):
        sa.Table(name, metadata, *(sa.Column(column, sa.Uuid()) for column in columns), schema="public")
    metadata.create_all(op.get_bind(), tables=tables, checkfirst=False)
    op.execute("""
        DO $grant$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
                GRANT SELECT ON public.capability_manifests, public.capability_manifest_revisions,
                    public.capability_verifications TO lighthouse_runtime;
            END IF;
        END $grant$;
    """)

    _publish_authority()


def _publish_authority() -> None:
    """Allow only a current, claimed exact-body Owner publication."""
    op.execute("""
        CREATE FUNCTION public.lighthouse_publish_capability_manifest(
            subject_kind text, subject_uid uuid, p_operation uuid, raw_body bytea,
            canonical_document bytea, new_manifest_uid uuid, new_revision_uid uuid
        ) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $publish$
        DECLARE
            v_path text; target_agent uuid; target_runtime uuid; owner_id uuid; owner_epoch bigint;
            seen_uid uuid; seen_number bigint; document jsonb; manifest public.capability_manifests%ROWTYPE;
            now_at timestamptz; body jsonb;
        BEGIN
            IF subject_kind IS NULL OR subject_kind NOT IN ('agent','runtime') OR subject_uid IS NULL OR
               p_operation IS NULL OR raw_body IS NULL OR octet_length(raw_body) > 32768 OR
               canonical_document IS NULL OR octet_length(canonical_document) > 16384 OR
               new_manifest_uid IS NULL OR new_revision_uid IS NULL THEN
                RETURN NULL;
            END IF;
            v_path := '/api/' || CASE subject_kind WHEN 'agent' THEN 'agents/' ELSE 'runtimes/' END ||
                subject_uid::text || '/capability-manifest';
            IF subject_kind = 'agent' THEN
                SELECT a.uid INTO target_agent FROM public.agents a WHERE a.uid = subject_uid FOR UPDATE;
            ELSE
                target_runtime := subject_uid;
                SELECT r.agent_uid INTO target_agent FROM public.agent_runtimes r WHERE r.uid = subject_uid FOR UPDATE;
            END IF;
            IF target_agent IS NULL THEN RETURN NULL; END IF;

            now_at := clock_timestamp();
            SELECT s.owner_uid, g.epoch INTO owner_id, owner_epoch
            FROM public.owner_grants g
            JOIN public.owner_sessions s ON s.uid = g.session_uid
            JOIN public.installation_security i ON i.owner_uid = s.owner_uid
            WHERE g.operation_uid = p_operation AND g.method = 'POST'
              AND g.path = v_path AND g.body_digest = sha256(raw_body)
              AND s.authority_epoch = g.epoch AND i.authority_epoch = g.epoch AND i.mode = 'ready'
              AND s.revoked_at IS NULL AND s.created_at <= s.last_activity_at AND s.last_activity_at <= now_at
              AND s.created_at + interval '8 hours' > now_at AND s.last_activity_at + interval '15 minutes' > now_at
              AND g.verified_at IS NOT NULL AND g.claimed_at IS NOT NULL AND g.outcome IS NULL
              AND g.issued_at <= now_at AND g.expires_at > now_at;
            IF owner_id IS NULL THEN RETURN NULL; END IF;

            body := convert_from(raw_body, 'UTF8')::jsonb;
            document := convert_from(canonical_document, 'UTF8')::jsonb;
            IF jsonb_typeof(body) <> 'object' OR jsonb_typeof(document) <> 'object' OR
               NOT (body ?& ARRAY['expected_revision_uid','expected_high_water','document','document_digest']) OR
               (SELECT count(*) FROM jsonb_object_keys(body)) <> 4 OR
               body->'document' IS DISTINCT FROM document OR
               body->>'document_digest' IS DISTINCT FROM encode(sha256(canonical_document), 'hex') OR
               jsonb_typeof(body->'expected_high_water') <> 'number' OR
               body->>'expected_high_water' !~ '^(0|[1-9][0-9]{0,18})$' THEN
                RETURN NULL;
            END IF;
            seen_uid := (body->>'expected_revision_uid')::uuid;
            seen_number := (body->>'expected_high_water')::bigint;
            IF (seen_uid IS NULL) IS DISTINCT FROM (seen_number = 0) OR seen_number = 9223372036854775807 THEN
                RETURN NULL;
            END IF;
            SELECT m.* INTO manifest FROM public.capability_manifests m
                WHERE m.agent_uid = target_agent AND m.runtime_uid IS NOT DISTINCT FROM target_runtime FOR UPDATE;
            IF NOT FOUND THEN
                IF seen_uid IS NOT NULL THEN RETURN NULL; END IF;
                INSERT INTO public.capability_manifests (uid, agent_uid, runtime_uid, high_water, confirmed_epoch)
                    VALUES (new_manifest_uid, target_agent, target_runtime, 0, 0)
                    RETURNING * INTO manifest;
            END IF;
            IF manifest.revision_uid IS DISTINCT FROM seen_uid OR manifest.high_water <> seen_number THEN
                RETURN NULL;
            END IF;
            INSERT INTO public.capability_manifest_revisions
                (uid, manifest_uid, ordinal, document, digest, owner_uid, owner_operation_uid, accepting_epoch, recorded_at)
                VALUES (new_revision_uid, manifest.uid, seen_number + 1, document, sha256(canonical_document),
                        owner_id, p_operation, owner_epoch, now_at);
            UPDATE public.capability_manifests SET revision_uid = new_revision_uid, high_water = seen_number + 1,
                confirmed_epoch = owner_epoch WHERE uid = manifest.uid;
            RETURN new_revision_uid;
        EXCEPTION WHEN data_exception OR unique_violation THEN
            RETURN NULL;
        END $publish$;
        REVOKE EXECUTE ON FUNCTION public.lighthouse_publish_capability_manifest(text, uuid, uuid, bytea, bytea, uuid, uuid) FROM PUBLIC;
        DO $grant$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
                GRANT EXECUTE ON FUNCTION public.lighthouse_publish_capability_manifest(text, uuid, uuid, bytea, bytea, uuid, uuid)
                    TO lighthouse_runtime;
            END IF;
        END $grant$;
    """)


def downgrade() -> None:
    """Remove only unused tables; protect published history against downgrade."""
    op.execute("""
        DO $hold$ BEGIN
            IF EXISTS (SELECT 1 FROM public.capability_manifests) THEN
                RAISE EXCEPTION 'Published capability history must be preserved';
            END IF;
        END $hold$;
    """)
    op.execute("DROP FUNCTION public.lighthouse_publish_capability_manifest(text, uuid, uuid, bytea, bytea, uuid, uuid)")
    op.drop_table("capability_verifications", schema="public")
    op.drop_constraint("fk_cap_manifest_exact_head", "capability_manifests", type_="foreignkey", schema="public")
    op.drop_table("capability_manifest_revisions", schema="public")
    op.drop_table("capability_manifests", schema="public")

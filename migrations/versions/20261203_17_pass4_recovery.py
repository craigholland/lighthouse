"""Retire Pass 4 authority and retain independent public recovery gaps."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261203_17"
down_revision = "20261203_16"
branch_labels = depends_on = None

_SHAPE = "(participation_mode = 'normal' AND participation_version = 0 AND participation_owner_operation_uid IS NULL AND participation_recovery_uid IS NULL AND participation_changed_at IS NULL) OR (participation_mode IN ('normal','draining') AND participation_version > 0 AND ((participation_owner_operation_uid IS NULL) <> (participation_recovery_uid IS NULL)) AND participation_changed_at IS NOT NULL)"
_ORIGINAL_SHAPE = "(participation_mode = 'normal' AND participation_version = 0 AND participation_owner_operation_uid IS NULL AND participation_changed_at IS NULL) OR (participation_mode IN ('normal','draining') AND participation_version > 0 AND participation_owner_operation_uid IS NOT NULL AND participation_changed_at IS NOT NULL)"
_GAPS = "jsonb_typeof(pass4_gaps) = 'object' AND octet_length(pass4_gaps::text) <= 4194304"


def upgrade() -> None:
    """Augment durable recovery receipts and preserve participation author provenance."""
    op.add_column("runtime_recovery_receipts", sa.Column("pass4_gaps", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")), schema="public")
    op.create_check_constraint(op.f("ck_runtime_recovery_receipts_pass4_gaps"),"runtime_recovery_receipts",_GAPS,schema="public")
    op.add_column("agent_runtimes",sa.Column("participation_recovery_uid",sa.Uuid()),schema="public")
    op.create_foreign_key("fk_runtime_participation_recovery","agent_runtimes","runtime_recovery_receipts",
                          ["participation_recovery_uid"],["uid"],source_schema="public",referent_schema="public")
    op.drop_constraint(op.f("ck_agent_runtimes_participation_shape"),"agent_runtimes",type_="check",schema="public")
    op.create_check_constraint(op.f("ck_agent_runtimes_participation_shape"),"agent_runtimes",_SHAPE,schema="public")
    op.execute("""
        CREATE FUNCTION public.lighthouse_reconcile_pass4(p_operation uuid, p_modes jsonb)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $recover$
        DECLARE captured_time timestamptz; updated_rows integer;
        BEGIN
            SELECT r.recovered_at INTO captured_time
            FROM public.runtime_recovery_receipts r
            JOIN public.owner_operator_operations o ON o.uid=r.uid
            JOIN public.installation_security i ON i.uid=r.installation_uid AND o.owner_uid=i.owner_uid
            WHERE r.uid=p_operation AND o.mode='recovery_pending' AND o.next_epoch=r.authority_epoch
              AND i.authority_epoch<=o.prior_epoch AND o.committed_at IS NULL AND o.abandoned_at IS NULL
              AND o.assertion_attempted IS NOT NULL AND o.expires_at>clock_timestamp();
            IF captured_time IS NULL OR p_modes IS NULL OR jsonb_typeof(p_modes)<>'array' OR jsonb_array_length(p_modes)>16384 THEN
                RETURN false;
            END IF;
            UPDATE public.agent_runtimes t SET
                participation_mode = m.mode, participation_version = m.version,
                participation_owner_operation_uid = NULL, participation_recovery_uid = p_operation,
                participation_changed_at = captured_time
            FROM jsonb_to_recordset(p_modes) AS m(uid uuid,mode text,version bigint)
            WHERE t.uid=m.uid AND m.mode IN ('normal','draining') AND m.version>=t.participation_version
              AND m.version>0;
            GET DIAGNOSTICS updated_rows=ROW_COUNT;
            IF updated_rows<>jsonb_array_length(p_modes) THEN RETURN false; END IF;
            UPDATE public.runtime_integrations SET closed_at=greatest(captured_time,bound_at) WHERE closed_at IS NULL;
            UPDATE public.runtime_session_presence SET execution_verifier=NULL
                WHERE execution_verifier IS NOT NULL;
            DELETE FROM public.runtime_presence_challenges;
            RETURN true;
        END $recover$;
        REVOKE EXECUTE ON FUNCTION public.lighthouse_reconcile_pass4(uuid,jsonb) FROM PUBLIC;
        CREATE FUNCTION public.lighthouse_participation_current_owner() RETURNS trigger LANGUAGE plpgsql
          SET search_path=pg_catalog,public AS $clear$
        BEGIN
            IF NEW.participation_owner_operation_uid IS NOT NULL
               AND NEW.participation_owner_operation_uid IS DISTINCT FROM OLD.participation_owner_operation_uid THEN
                NEW.participation_recovery_uid := NULL;
            END IF;
            RETURN NEW;
        END $clear$;
        CREATE TRIGGER runtime_participation_current_owner BEFORE UPDATE OF participation_owner_operation_uid
            ON public.agent_runtimes FOR EACH ROW EXECUTE FUNCTION public.lighthouse_participation_current_owner();
        DO $grant$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname='lighthouse_runtime') THEN
                GRANT EXECUTE ON FUNCTION public.lighthouse_reconcile_pass4(uuid,jsonb) TO lighthouse_runtime;
            END IF;
        END $grant$;
    """)
    _publish_above_floor()


def downgrade() -> None:
    """Allow an unused schema rollback, never discard protected recovery evidence."""
    op.execute("""
        DO $hold$ BEGIN
            IF EXISTS (SELECT 1 FROM public.runtime_recovery_receipts WHERE pass4_gaps<>'{}'::jsonb) THEN
                RAISE EXCEPTION 'Pass 4 protected recovery evidence must be retained';
            END IF;
        END $hold$;
        DROP TRIGGER runtime_participation_current_owner ON public.agent_runtimes;
        DROP FUNCTION public.lighthouse_participation_current_owner();
        DROP FUNCTION public.lighthouse_reconcile_pass4(uuid,jsonb);
    """)
    _publish_original()
    op.drop_constraint(op.f("ck_agent_runtimes_participation_shape"),"agent_runtimes",type_="check",schema="public")
    op.drop_constraint("fk_runtime_participation_recovery","agent_runtimes",type_="foreignkey",schema="public")
    op.drop_column("agent_runtimes","participation_recovery_uid",schema="public")
    op.create_check_constraint(op.f("ck_agent_runtimes_participation_shape"),"agent_runtimes",_ORIGINAL_SHAPE,schema="public")
    op.drop_column("runtime_recovery_receipts","pass4_gaps",schema="public")

def _publish_above_floor() -> None:
    """Allow only a current, claimed exact-body Owner publication."""
    op.execute("""
        CREATE OR REPLACE FUNCTION public.lighthouse_publish_capability_manifest(
            subject_kind text, subject_uid uuid, p_operation uuid, raw_body bytea,
            canonical_document bytea, new_manifest_uid uuid, new_revision_uid uuid
        ) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $publish$
        DECLARE
            v_path text; target_agent uuid; target_runtime uuid; owner_id uuid; owner_epoch bigint;
            seen_uid uuid; seen_number bigint; document jsonb; manifest public.capability_manifests%ROWTYPE;
            now_at timestamptz; body jsonb; v_floor bigint; v_aggregate uuid; v_next bigint;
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
            SELECT (g->>'high_water')::bigint,(g->>'uid')::uuid INTO v_floor,v_aggregate
              FROM public.runtime_recovery_receipts rr
              CROSS JOIN LATERAL jsonb_array_elements(coalesce(rr.pass4_gaps->'manifest_heads','[]'::jsonb)) AS g
             WHERE (g->>'agent_uid')::uuid=target_agent AND (g->>'runtime_uid')::uuid IS NOT DISTINCT FROM target_runtime
             ORDER BY (g->>'high_water')::bigint DESC LIMIT 1;
            IF coalesce(v_floor,0)=9223372036854775807 THEN RETURN NULL; END IF;
            IF manifest.uid IS NULL THEN
                IF seen_uid IS NOT NULL THEN RETURN NULL; END IF;
                INSERT INTO public.capability_manifests (uid, agent_uid, runtime_uid, high_water, confirmed_epoch)
                    VALUES (coalesce(v_aggregate,new_manifest_uid), target_agent, target_runtime, 0, 0)
                    RETURNING * INTO manifest;
            END IF;
            IF manifest.revision_uid IS DISTINCT FROM seen_uid OR manifest.high_water <> seen_number THEN
                RETURN NULL;
            END IF;
            v_next := greatest(seen_number,coalesce(v_floor,0))+1;
            INSERT INTO public.capability_manifest_revisions
                (uid, manifest_uid, ordinal, document, digest, owner_uid, owner_operation_uid, accepting_epoch, recorded_at)
                VALUES (new_revision_uid, manifest.uid, v_next, document, sha256(canonical_document),
                        owner_id, p_operation, owner_epoch, now_at);
            UPDATE public.capability_manifests SET revision_uid = new_revision_uid, high_water = v_next,
                confirmed_epoch = owner_epoch WHERE uid = manifest.uid;
            RETURN new_revision_uid;
        EXCEPTION WHEN data_exception OR unique_violation THEN
            RETURN NULL;
        END $publish$;
    """)


def _publish_original() -> None:
    """Allow only a current, claimed exact-body Owner publication."""
    op.execute("""
        CREATE OR REPLACE FUNCTION public.lighthouse_publish_capability_manifest(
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
    """)

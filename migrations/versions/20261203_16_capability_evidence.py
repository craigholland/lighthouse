"""Restrict capability evidence writes to current exact Owner grants and unbranched chains."""

from alembic import op

revision = "20261203_16"
down_revision = "20261203_15"
branch_labels = depends_on = None


def upgrade() -> None:
    """Create a narrowly callable append operation; grant no table mutations."""
    op.execute("""
        CREATE FUNCTION public.lighthouse_append_capability_verification(
            p_revision uuid, p_operation uuid, p_body bytea, p_new_uid uuid, p_withdraw boolean
        ) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $append$
        DECLARE
            v_path text; v_owner uuid; v_epoch bigint; v_now timestamptz;
            v_body jsonb; v_public jsonb; v_revision public.capability_manifest_revisions%ROWTYPE;
            v_head public.capability_verifications%ROWTYPE; v_previous uuid; v_runtime uuid;
            v_name text; v_kind text; v_profile text; v_outcome text; v_reason text;
            v_criterion bytea; v_scope bytea; v_tested_at timestamptz;
        BEGIN
            IF p_revision IS NULL OR p_operation IS NULL OR p_body IS NULL OR octet_length(p_body) > 4096
               OR p_new_uid IS NULL OR p_withdraw IS NULL THEN RETURN NULL; END IF;
            v_path := '/api/capability-manifest-revisions/' || p_revision::text || '/verifications' ||
                CASE WHEN p_withdraw THEN '/withdrawal' ELSE '' END;
            SELECT r.* INTO v_revision
                FROM public.capability_manifest_revisions r WHERE r.uid = p_revision;
            IF NOT FOUND THEN RETURN NULL; END IF;

            -- All writes to a manifest share its transaction lock. Recheck the
            -- exact fresh grant and the manifest head after waiting for it.
            PERFORM 1 FROM public.capability_manifests m WHERE m.uid = v_revision.manifest_uid FOR UPDATE;
            v_now := clock_timestamp();
            SELECT s.owner_uid, g.epoch INTO v_owner, v_epoch
            FROM public.owner_grants g
            JOIN public.owner_sessions s ON s.uid = g.session_uid
            JOIN public.installation_security i ON i.owner_uid = s.owner_uid
            WHERE g.operation_uid = p_operation AND g.method = 'POST'
              AND g.path = v_path AND g.body_digest = sha256(p_body)
              AND s.authority_epoch = g.epoch AND i.authority_epoch = g.epoch AND i.mode = 'ready'
              AND s.revoked_at IS NULL AND s.created_at <= s.last_activity_at AND s.last_activity_at <= v_now
              AND s.created_at + interval '8 hours' > v_now AND s.last_activity_at + interval '15 minutes' > v_now
              AND g.verified_at IS NOT NULL AND g.claimed_at IS NOT NULL AND g.outcome IS NULL
              AND g.issued_at <= v_now AND g.expires_at > v_now;
            IF v_owner IS NULL THEN RETURN NULL; END IF;
            SELECT m.runtime_uid INTO v_runtime FROM public.capability_manifests m
              WHERE m.uid = v_revision.manifest_uid AND m.revision_uid = p_revision AND m.confirmed_epoch = v_epoch;
            IF NOT FOUND THEN RETURN NULL; END IF;

            v_body := convert_from(p_body, 'UTF8')::jsonb;
            IF jsonb_typeof(v_body) <> 'object' OR NOT (v_body ? 'expected_verification_uid')
               OR (SELECT count(*) FROM jsonb_object_keys(v_body)) <> 2 THEN RETURN NULL; END IF;
            v_previous := (v_body->>'expected_verification_uid')::uuid;

            IF p_withdraw THEN
                v_reason := v_body->>'reason';
                IF v_previous IS NULL OR v_reason IS NULL OR length(v_reason) NOT BETWEEN 1 AND 240
                    OR jsonb_typeof(v_body->'reason') <> 'string' THEN RETURN NULL; END IF;
                SELECT prior.* INTO v_head FROM public.capability_verifications prior
                    WHERE prior.uid = v_previous AND prior.revision_uid = p_revision
                      AND prior.record_kind = 'accepted_result';
                IF NOT FOUND THEN RETURN NULL; END IF;
                v_name := v_head.capability;
                v_kind := v_head.claim_kind;
                v_profile := v_head.profile;
                v_criterion := v_head.criterion_digest;
                v_scope := v_head.scope_digest;
            ELSE
                v_public := v_body->'report';
                v_name := v_public->>'capability';
                v_kind := v_public->>'claim_kind';
                v_profile := v_public->>'profile';
                v_outcome := v_public->>'outcome';
                v_tested_at := (v_public->>'tested_at')::timestamptz;
                v_criterion := decode(v_public->>'criterion_digest', 'hex');
                IF jsonb_typeof(v_public) <> 'object' OR v_name IS NULL OR v_kind IS NULL
                   OR v_profile IS NULL OR v_outcome IS NULL OR v_criterion IS NULL
                   OR v_tested_at IS NULL OR v_tested_at > v_now OR NOT (v_public ?& ARRAY[
                       'capability','claim_kind','profile','criterion','criterion_version','criterion_digest',
                       'outcome','implementation_source','reference','evidence_digest','digest_source',
                       'evidence_run_uid','producer','verifier','tested_at','factors'])
                   OR (SELECT count(*) FROM jsonb_object_keys(v_public)) <> 16
                   OR v_profile NOT IN ('manifest_structure_v1','adapter_conformance_v1','environment_snapshot_v1')
                   OR (v_profile <> 'manifest_structure_v1' AND v_kind <> 'integration')
                   OR (v_profile = 'environment_snapshot_v1' AND v_runtime IS NULL)
                   OR jsonb_typeof(v_public->'factors') <> 'object'
                   OR NOT EXISTS (
                      SELECT 1 FROM jsonb_array_elements(v_revision.document->'claims') claim
                       WHERE claim->>'name' = v_name AND claim->>'kind' = v_kind
                         AND claim->>'implementation_source' = v_public->>'implementation_source'
                   ) THEN RETURN NULL; END IF;
                -- Compare fixed scope facts, not outcome, evidence run or test timestamp.
                -- Revision identity, name/kind/profile and criterion digest also key the chain.
                v_scope := sha256(convert_to(jsonb_build_object(
                    'criterion',v_public->'criterion','criterion_version',v_public->'criterion_version',
                    'factors',v_public->'factors')::text,'UTF8'));
            END IF;

            SELECT record.* INTO v_head FROM public.capability_verifications record
              WHERE record.revision_uid = p_revision AND record.capability = v_name AND record.claim_kind = v_kind
                AND record.profile = v_profile AND record.criterion_digest = v_criterion AND record.scope_digest = v_scope
                AND NOT EXISTS (SELECT 1 FROM public.capability_verifications child WHERE child.previous_uid = record.uid);
            IF v_head.uid IS DISTINCT FROM v_previous THEN RETURN NULL; END IF;
            IF NOT p_withdraw THEN
                IF (v_previous IS NOT NULL AND v_tested_at <= coalesce(v_head.tested_at, v_head.recorded_at)) OR EXISTS (
                    SELECT 1 FROM public.capability_verifications prior WHERE prior.revision_uid = p_revision
                      AND prior.capability = v_name AND prior.claim_kind = v_kind
                      AND prior.profile = v_profile AND prior.criterion_digest = v_criterion AND prior.scope_digest = v_scope
                      AND prior.report->>'evidence_run_uid' = v_public->>'evidence_run_uid'
                ) THEN RETURN NULL; END IF;
            END IF;

            INSERT INTO public.capability_verifications (
                uid, manifest_uid, revision_uid, capability, claim_kind, profile, criterion_digest, scope_digest,
                record_kind, previous_uid, owner_uid, owner_operation_uid, accepting_epoch, recorded_at,
                outcome, report, tested_at, withdrawal_reason
            ) VALUES (
                p_new_uid, v_revision.manifest_uid, p_revision, v_name, v_kind, v_profile, v_criterion, v_scope,
                CASE WHEN p_withdraw THEN 'acceptance_withdrawal' ELSE 'accepted_result' END,
                v_previous, v_owner, p_operation, v_epoch, v_now, v_outcome, v_public, v_tested_at, v_reason
            );
            RETURN p_new_uid;
        EXCEPTION WHEN data_exception OR integrity_constraint_violation THEN
            RETURN NULL;
        END $append$;
        REVOKE EXECUTE ON FUNCTION public.lighthouse_append_capability_verification(uuid, uuid, bytea, uuid, boolean) FROM PUBLIC;
        DO $grant$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
                GRANT EXECUTE ON FUNCTION public.lighthouse_append_capability_verification(uuid, uuid, bytea, uuid, boolean)
                    TO lighthouse_runtime;
            END IF;
        END $grant$;
    """)


def downgrade() -> None:
    """Disable further appends without discarding previously accepted evidence."""
    op.execute("DROP FUNCTION public.lighthouse_append_capability_verification(uuid, uuid, bytea, uuid, boolean)")

"""Allow participation CAS only through a claimed, exact Owner operation."""
from alembic import op

revision = "20261203_14"
down_revision = "20261203_13"
branch_labels = depends_on = None


def upgrade() -> None:
    """Grant only the narrow exact-body mutation, not mode column UPDATE."""
    op.execute("""
        CREATE FUNCTION public.lighthouse_set_runtime_participation(p_runtime uuid, p_operation uuid, p_body bytea)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $grant$
        DECLARE body jsonb; desired text; seen bigint; measured timestamptz;
        BEGIN
            IF p_runtime IS NULL OR p_operation IS NULL OR p_body IS NULL OR octet_length(p_body) > 1024 THEN
                RETURN false;
            END IF;
            SELECT clock_timestamp() INTO measured;
            IF NOT EXISTS (
                SELECT 1 FROM public.owner_grants g
                JOIN public.owner_sessions s ON s.uid = g.session_uid
                JOIN public.installation_security i ON i.owner_uid = s.owner_uid
                WHERE g.operation_uid = p_operation AND g.method = 'POST'
                  AND g.path = '/api/runtimes/' || p_runtime::text || '/participation-mode'
                  AND g.body_digest = sha256(p_body) AND g.epoch = s.authority_epoch AND i.authority_epoch = g.epoch
                  AND i.mode = 'ready' AND s.revoked_at IS NULL AND g.verified_at IS NOT NULL
                  AND g.claimed_at IS NOT NULL AND g.outcome IS NULL AND g.issued_at <= measured AND g.expires_at > measured
            ) THEN
                RETURN false;
            END IF;
            body := convert_from(p_body, 'UTF8')::jsonb;
            IF jsonb_typeof(body) <> 'object' OR NOT (body ? 'mode' AND body ? 'expected_version') OR
               (SELECT count(*) FROM jsonb_object_keys(body)) <> 2 OR jsonb_typeof(body->'expected_version') <> 'number'
               OR body->>'expected_version' !~ '^(0|[1-9][0-9]{0,18})$' THEN
                RETURN false;
            END IF;
            desired := body->>'mode';
            seen := (body->>'expected_version')::bigint;
            IF desired IS NULL OR desired NOT IN ('normal', 'draining') OR seen = 9223372036854775807 THEN
                RETURN false;
            END IF;
            UPDATE public.agent_runtimes
            SET participation_mode = desired, participation_version = seen + 1,
                participation_owner_operation_uid = p_operation, participation_changed_at = measured
            WHERE uid = p_runtime AND participation_version = seen AND participation_mode <> desired
              AND participation_owner_operation_uid IS DISTINCT FROM p_operation;
            RETURN FOUND;
        EXCEPTION WHEN data_exception THEN
            RETURN false;
        END $grant$;
        REVOKE EXECUTE ON FUNCTION public.lighthouse_set_runtime_participation(uuid, uuid, bytea) FROM PUBLIC;
        DO $role$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
                GRANT EXECUTE ON FUNCTION public.lighthouse_set_runtime_participation(uuid, uuid, bytea)
                    TO lighthouse_runtime;
            END IF;
        END $role$;
    """)


def downgrade() -> None:
    """Revoke the capability without changing recorded Owner intent."""
    op.execute("DROP FUNCTION public.lighthouse_set_runtime_participation(uuid, uuid, bytea)")

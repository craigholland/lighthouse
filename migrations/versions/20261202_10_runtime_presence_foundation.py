"""Append immutable integration bindings and one current projection per Runtime Session."""

from uuid import uuid4

from alembic import context, op
import sqlalchemy as sa

revision = "20261202_10"
down_revision = "20261202_09"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Preserve original receipts and backfill only the original lease and available verifier."""
    if context.is_offline_mode():
        raise RuntimeError("Runtime presence backfill requires an online Alembic connection")

    op.create_unique_constraint("uq_runtime_agent_binding", "agent_runtimes", ["uid", "agent_uid"], schema="public")
    op.create_unique_constraint("uq_runtime_session_presence_binding", "runtime_sessions",
                                ["uid", "runtime_uid", "authority_epoch", "fence_counter"], schema="public")
    op.create_table(
        "runtime_integrations",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("runtime_uid", sa.Uuid(), nullable=False),
        sa.Column("agent_uid", sa.Uuid(), nullable=False),
        sa.Column("adapter_id", sa.Text(), nullable=False),
        sa.Column("adapter_version", sa.Text(), nullable=False),
        sa.Column("protocol_profile_digest", sa.Text(), nullable=False),
        sa.Column("configuration_fingerprint", sa.Text(), nullable=False),
        sa.Column("environment_uid", sa.Uuid(), nullable=False),
        sa.Column("context_id", sa.Text(), nullable=False),
        sa.Column("owner_operation_uid", sa.Uuid(), nullable=False),
        sa.Column("bound_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("uid", "runtime_uid", name="uq_runtime_integration_binding"),
        sa.UniqueConstraint("owner_operation_uid", name="uq_runtime_integration_owner_operation"),
        sa.ForeignKeyConstraint(["runtime_uid", "agent_uid"], ["public.agent_runtimes.uid", "public.agent_runtimes.agent_uid"],
                                name="fk_runtime_integration_exact_agent"),
        sa.ForeignKeyConstraint(["owner_operation_uid"], ["public.owner_grants.operation_uid"],
                                name="fk_runtime_integration_owner_operation"),
        sa.CheckConstraint("closed_at IS NULL OR closed_at >= bound_at", name=op.f("ck_runtime_integration_interval")),
        sa.CheckConstraint("protocol_profile_digest ~ '^[0-9a-f]{64}$' AND configuration_fingerprint ~ '^[0-9a-f]{64}$'",
                           name=op.f("ck_runtime_integration_digests")),
        sa.CheckConstraint("octet_length(adapter_id) BETWEEN 1 AND 96 AND octet_length(adapter_version) BETWEEN 1 AND 96 "
                           "AND octet_length(context_id) BETWEEN 1 AND 256",
                           name=op.f("ck_runtime_integration_fields")),
        schema="public",
    )
    op.create_index("uq_runtime_integration_current", "runtime_integrations", ["runtime_uid"], unique=True,
                    postgresql_where=sa.text("closed_at IS NULL"), schema="public")
    op.create_index("uq_runtime_context_current", "runtime_integrations", ["adapter_id", "environment_uid", "context_id"],
                    unique=True, postgresql_where=sa.text("closed_at IS NULL"), schema="public")

    op.create_table(
        "runtime_session_presence",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("session_uid", sa.Uuid(), nullable=False),
        sa.Column("runtime_uid", sa.Uuid(), nullable=False),
        sa.Column("integration_uid", sa.Uuid()),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("fence_counter", sa.BigInteger(), nullable=False),
        sa.Column("current_lease_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("execution_verifier", sa.LargeBinary()),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("closed_intent_number", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint("session_uid", name="uq_runtime_session_presence_session"),
        sa.ForeignKeyConstraint(["session_uid", "runtime_uid", "authority_epoch", "fence_counter"],
                                ["public.runtime_sessions.uid", "public.runtime_sessions.runtime_uid",
                                 "public.runtime_sessions.authority_epoch", "public.runtime_sessions.fence_counter"],
                                name="fk_runtime_presence_exact_session"),
        sa.ForeignKeyConstraint(["integration_uid", "runtime_uid"], ["public.runtime_integrations.uid",
                                                                    "public.runtime_integrations.runtime_uid"],
                                name="fk_runtime_presence_exact_integration"),
        sa.CheckConstraint("sequence >= 0 AND closed_intent_number >= sequence",
                           name=op.f("ck_runtime_presence_counters")),
        sa.CheckConstraint("execution_verifier IS NULL OR octet_length(execution_verifier) = 32",
                           name=op.f("ck_runtime_presence_verifier")),
        schema="public",
    )
    _backfill_presence()
    _install_guards()


def _backfill_presence() -> None:
    """Allocate independent UUIDv4 IDs in bounded batches, copying no unusable verifier."""
    connection = op.get_bind()
    select_batch = sa.text("""
        SELECT s.uid AS session_uid, s.runtime_uid, s.authority_epoch, s.fence_counter,
               s.lease_expires_at AS current_lease_expires_at,
               CASE WHEN s.terminated_at IS NULL AND s.lease_expires_at > transaction_timestamp()
                         AND p.recovery_expires_at > transaction_timestamp()
                    THEN p.execution_verifier END AS execution_verifier
        FROM public.runtime_sessions AS s
        JOIN public.runtime_authentication_operations AS p ON p.uid = s.operation_uid
        WHERE CAST(:after AS uuid) IS NULL OR s.uid > CAST(:after AS uuid)
        ORDER BY s.uid
        LIMIT 512
    """)
    insert_batch = sa.text("""
        INSERT INTO public.runtime_session_presence
            (uid, session_uid, runtime_uid, authority_epoch, fence_counter, current_lease_expires_at,
             execution_verifier, sequence, closed_intent_number)
        VALUES (:uid, :session_uid, :runtime_uid, :authority_epoch, :fence_counter, :current_lease_expires_at,
                :execution_verifier, 0, 0)
    """)
    after = None
    while rows := connection.execute(select_batch, {"after": after}).mappings().all():
        connection.execute(insert_batch, [{**row, "uid": uuid4()} for row in rows])
        after = rows[-1]["session_uid"]


def _install_guards() -> None:
    """Prevent binding rewrites and limit the runtime database role to exact columns."""
    op.execute("""
        CREATE FUNCTION public.lighthouse_guard_runtime_integration() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $guard$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Runtime integration history is immutable';
            END IF;
            IF OLD.closed_at IS NOT NULL OR NEW.closed_at IS NULL OR
               (to_jsonb(OLD) - 'closed_at') IS DISTINCT FROM (to_jsonb(NEW) - 'closed_at') THEN
                RAISE EXCEPTION 'Only one Runtime integration closure is allowed';
            END IF;
            RETURN NEW;
        END $guard$;
        CREATE TRIGGER lighthouse_guard_runtime_integration
        BEFORE UPDATE OR DELETE ON public.runtime_integrations
        FOR EACH ROW EXECUTE FUNCTION public.lighthouse_guard_runtime_integration();
    """)
    op.execute("""
        CREATE FUNCTION public.lighthouse_retire_presence_verifier() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $retire$
        BEGIN
            UPDATE public.runtime_session_presence SET execution_verifier = NULL
            WHERE session_uid = NEW.uid AND execution_verifier IS NOT NULL;
            RETURN NEW;
        END $retire$;
        REVOKE ALL ON FUNCTION public.lighthouse_retire_presence_verifier() FROM PUBLIC;
        CREATE TRIGGER lighthouse_retire_presence_verifier
        AFTER UPDATE OF terminated_at ON public.runtime_sessions FOR EACH ROW
        WHEN (OLD.terminated_at IS NULL AND NEW.terminated_at IS NOT NULL)
        EXECUTE FUNCTION public.lighthouse_retire_presence_verifier();
    """)
    op.execute("""
        DO $grant$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
                GRANT SELECT, INSERT ON public.runtime_integrations, public.runtime_session_presence
                    TO lighthouse_runtime;
                GRANT UPDATE (closed_at) ON public.runtime_integrations TO lighthouse_runtime;
            END IF;
        END $grant$;
    """)


def downgrade() -> None:
    """Remove only empty new schema; never erase bindings or Session history."""
    op.execute("""
        DO $history$ BEGIN
            IF EXISTS (SELECT 1 FROM public.runtime_integrations)
                OR EXISTS (SELECT 1 FROM public.runtime_session_presence) THEN
                RAISE EXCEPTION 'Runtime integration and presence history must be preserved';
            END IF;
        END $history$;
    """)
    op.execute("DROP TRIGGER lighthouse_retire_presence_verifier ON public.runtime_sessions")
    op.execute("DROP FUNCTION public.lighthouse_retire_presence_verifier()")
    op.drop_table("runtime_session_presence", schema="public")
    op.drop_table("runtime_integrations", schema="public")
    op.execute("DROP FUNCTION public.lighthouse_guard_runtime_integration()")
    op.drop_constraint("uq_runtime_session_presence_binding", "runtime_sessions", type_="unique", schema="public")
    op.drop_constraint("uq_runtime_agent_binding", "agent_runtimes", type_="unique", schema="public")

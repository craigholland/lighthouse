"""Keep bounded metadata-only observation history and authoritative Owner participation."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261203_13"
down_revision = "20261202_12"
branch_labels = depends_on = None
_SCHEMA = "public"

def upgrade() -> None:
    """Append mode to the existing Runtime and observation to the bound Session."""
    runtime = "agent_runtimes"
    presence = "runtime_session_presence"
    op.add_column(runtime, sa.Column("participation_mode", sa.Text(), nullable=False, server_default="normal"), schema=_SCHEMA)
    op.add_column(runtime, sa.Column("participation_version", sa.BigInteger(), nullable=False, server_default=sa.text("0")), schema=_SCHEMA)
    op.add_column(runtime, sa.Column("participation_owner_operation_uid", sa.Uuid()), schema=_SCHEMA)
    op.add_column(runtime, sa.Column("participation_changed_at", sa.DateTime(timezone=True)), schema=_SCHEMA)
    op.create_check_constraint(op.f("ck_agent_runtimes_participation_shape"), runtime, "(participation_mode = 'normal' AND participation_version = 0 AND participation_owner_operation_uid IS NULL AND participation_changed_at IS NULL) OR (participation_mode IN ('normal','draining') AND participation_version > 0 AND participation_owner_operation_uid IS NOT NULL AND participation_changed_at IS NOT NULL)", schema=_SCHEMA)
    op.create_foreign_key("fk_runtime_participation_operation", runtime, "owner_grants",
                         ["participation_owner_operation_uid"], ["operation_uid"], source_schema=_SCHEMA, referent_schema=_SCHEMA)
    op.add_column(presence, sa.Column("observation_snapshot", JSONB()), schema=_SCHEMA)
    op.create_check_constraint(op.f("ck_runtime_session_presence_observation_bounds"), presence, "observation_snapshot IS NULL OR (jsonb_typeof(observation_snapshot) = 'object' AND octet_length(observation_snapshot::text) <= 8192)", schema=_SCHEMA)
    op.create_unique_constraint("uq_runtime_presence_observation_scope", presence,
                                ["uid", "runtime_uid", "integration_uid"], schema=_SCHEMA)
    op.create_table("runtime_observations",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("presence_uid", sa.Uuid(), nullable=False),
        sa.Column("runtime_uid", sa.Uuid(), nullable=False),
        sa.Column("integration_uid", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("snapshot", JSONB(), nullable=False),
        sa.ForeignKeyConstraint(["presence_uid", "runtime_uid", "integration_uid"],
            ["public.runtime_session_presence.uid", "public.runtime_session_presence.runtime_uid", "public.runtime_session_presence.integration_uid"],
            name="fk_runtime_observation_exact_scope"),
        sa.CheckConstraint("jsonb_typeof(snapshot) = 'object' AND octet_length(snapshot::text) <= 8192", name=op.f("ck_runtime_observations_payload")),
        schema=_SCHEMA)
    op.create_index("ix_runtime_observation_retention", "runtime_observations",
                    ["runtime_uid", "recorded_at", "uid"], schema=_SCHEMA)
    op.execute("""
        DO $grant$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
                GRANT SELECT, INSERT, DELETE ON public.runtime_observations TO lighthouse_runtime;
                GRANT UPDATE (observation_snapshot) ON public.runtime_session_presence TO lighthouse_runtime;
            END IF;
        END $grant$;
    """)

def downgrade() -> None:
    """Hold rather than discard observations or Owner participation changes."""
    op.execute("""
        DO $hold$ BEGIN
            IF EXISTS (SELECT 1 FROM public.runtime_observations)
               OR EXISTS (SELECT 1 FROM public.agent_runtimes WHERE participation_version <> 0)
               OR EXISTS (SELECT 1 FROM public.runtime_session_presence WHERE observation_snapshot IS NOT NULL) THEN
                RAISE EXCEPTION 'Observation and participation history must be preserved';
            END IF;
        END $hold$;
    """)
    op.drop_table("runtime_observations", schema=_SCHEMA)
    op.drop_constraint("uq_runtime_presence_observation_scope", "runtime_session_presence", type_="unique", schema=_SCHEMA)
    op.drop_constraint(op.f("ck_runtime_session_presence_observation_bounds"), "runtime_session_presence", type_="check", schema=_SCHEMA)
    op.drop_column("runtime_session_presence", "observation_snapshot", schema=_SCHEMA)
    op.drop_constraint("fk_runtime_participation_operation", "agent_runtimes", type_="foreignkey", schema=_SCHEMA)
    op.drop_constraint(op.f("ck_agent_runtimes_participation_shape"), "agent_runtimes", type_="check", schema=_SCHEMA)
    for column in ("participation_changed_at", "participation_owner_operation_uid", "participation_version", "participation_mode"):
        op.drop_column("agent_runtimes", column, schema=_SCHEMA)

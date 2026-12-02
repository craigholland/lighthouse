"""Persist Pass 2 Registry identities without changing existing rows."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "20261202_08"
down_revision = "20261202_07"
branch_labels = None
depends_on = None

_STATUS = "status IN ('active','suspended','retired')"
_INTERVAL = (
    "(ended_at IS NULL AND close_reason IS NULL) OR "
    "(ended_at IS NOT NULL AND ended_at >= started_at AND close_reason IS NOT NULL "
    "AND close_reason IN ('explicit','reassigned','runtime_retired','machine_retired'))"
)
_ASSOCIATIONS = "runtime_machine_associations"


def _identity_columns():
    """Create fresh Alembic columns for one Registry identity; do not reuse columns across tables."""
    return (
        sa.Column("uid", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
    )


def upgrade() -> None:
    """Append constrained Registry tables and least-privilege runtime grants."""
    op.create_table("agents", *_identity_columns(),
                    sa.CheckConstraint(_STATUS, name=op.f("ck_agents_valid_status")), schema="public")
    op.create_table(
        "machines", *_identity_columns(), sa.Column("operating_system", sa.Text(), nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retired_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(_STATUS, name=op.f("ck_machines_valid_status")),
        sa.CheckConstraint(
            "(status = 'retired' AND retired_at IS NOT NULL AND retired_at >= registered_at) OR "
            "(status <> 'retired' AND retired_at IS NULL)",
            name=op.f("ck_machines_valid_retirement"),
        ),
        schema="public",
    )
    op.create_table(
        "agent_runtimes", *_identity_columns(), sa.Column("agent_uid", UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(["agent_uid"], ["public.agents.uid"], name="fk_agent_runtimes_agent_uid_agents"),
        sa.CheckConstraint("status IN ('pending_enrollment','active','suspended','retired')",
                           name=op.f("ck_agent_runtimes_valid_status")),
        schema="public",
    )
    op.create_index("ix_agent_runtimes_agent_uid", "agent_runtimes", ["agent_uid"], schema="public")
    op.create_table(
        _ASSOCIATIONS,
        sa.Column("uid", UUID(as_uuid=True), primary_key=True),
        sa.Column("runtime_uid", UUID(as_uuid=True), nullable=False),
        sa.Column("machine_uid", UUID(as_uuid=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("close_reason", sa.Text()),
        sa.ForeignKeyConstraint(["runtime_uid"], ["public.agent_runtimes.uid"],
                                name="fk_runtime_machine_associations_runtime_uid_agent_runtimes"),
        sa.ForeignKeyConstraint(["machine_uid"], ["public.machines.uid"],
                                name="fk_runtime_machine_associations_machine_uid_machines"),
        sa.CheckConstraint(_INTERVAL, name=op.f("ck_runtime_machine_associations_valid_interval")),
        schema="public",
    )
    for key in ("runtime_uid", "machine_uid"):
        op.create_index("ix_runtime_machine_associations_" + key, _ASSOCIATIONS, [key], schema="public")
    op.create_index("uq_registry_one_open_machine_per_runtime", _ASSOCIATIONS, ["runtime_uid"],
                    unique=True, postgresql_where=sa.text("ended_at IS NULL"), schema="public")
    op.execute("""
        CREATE FUNCTION public.registry_close_once() RETURNS trigger
        LANGUAGE plpgsql AS $history$
        BEGIN
            IF OLD.ended_at IS NOT NULL OR NEW.ended_at IS NULL OR
               (OLD.uid, OLD.runtime_uid, OLD.machine_uid, OLD.started_at)
               IS DISTINCT FROM (NEW.uid, NEW.runtime_uid, NEW.machine_uid, NEW.started_at) THEN
                RAISE EXCEPTION 'Registry association can only be closed once' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $history$;
    """)
    op.execute("""
        CREATE TRIGGER registry_close_once BEFORE UPDATE ON public.runtime_machine_associations
        FOR EACH ROW EXECUTE FUNCTION public.registry_close_once()
    """)
    op.execute("""DO $registry_grants$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            GRANT SELECT, INSERT ON public.agents, public.machines, public.agent_runtimes,
                public.runtime_machine_associations TO lighthouse_runtime;
            GRANT UPDATE (status) ON public.agents, public.agent_runtimes TO lighthouse_runtime;
            GRANT UPDATE (status, retired_at) ON public.machines TO lighthouse_runtime;
            GRANT UPDATE (ended_at, close_reason) ON public.runtime_machine_associations TO lighthouse_runtime;
        END IF;
    END $registry_grants$""")


def downgrade() -> None:
    """Permit rollback only if it does not erase any persisted Registry history."""
    op.execute("""DO $registry_history$ BEGIN
        IF EXISTS (SELECT 1 FROM public.agents)
            OR EXISTS (SELECT 1 FROM public.machines)
            OR EXISTS (SELECT 1 FROM public.agent_runtimes)
            OR EXISTS (SELECT 1 FROM public.runtime_machine_associations) THEN
            RAISE EXCEPTION 'Registry history must be preserved';
        END IF;
    END $registry_history$""")
    for table in (_ASSOCIATIONS, "agent_runtimes", "machines", "agents"):
        op.drop_table(table, schema="public")
    op.execute("DROP FUNCTION public.registry_close_once()")

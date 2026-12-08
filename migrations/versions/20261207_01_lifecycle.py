"""Persist retained Runtime transitions and grant Backend-only assignment closure."""

from alembic import op

revision = "20261207_01"
down_revision = "20261206_02"


def upgrade() -> None:
    """Preserve existing suspension and make its ordinary cleanup path usable."""
    op.execute("""
        ALTER TABLE public.agent_runtimes ADD COLUMN lifecycle_changed_datetime timestamptz;
        UPDATE public.agent_runtimes SET lifecycle_changed_datetime = statement_timestamp()
          WHERE lifecycle = 'SUSPENDED';
        DO $permissions$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'lighthouse_backend') THEN
                GRANT UPDATE (lifecycle_changed_datetime) ON public.agent_runtimes TO lighthouse_backend;
                GRANT UPDATE (released_datetime) ON public.role_assignments TO lighthouse_backend;
                REVOKE DELETE ON public.projects FROM lighthouse_backend;
            END IF;
        END $permissions$;
    """)


def downgrade() -> None:
    """Restore prior privileges and remove only the lifecycle transition column."""
    op.execute("""
        DO $permissions$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'lighthouse_backend') THEN
                REVOKE UPDATE (lifecycle_changed_datetime) ON public.agent_runtimes FROM lighthouse_backend;
                REVOKE UPDATE (released_datetime) ON public.role_assignments FROM lighthouse_backend;
                GRANT DELETE ON public.projects TO lighthouse_backend;
            END IF;
        END $permissions$;
        ALTER TABLE public.agent_runtimes DROP COLUMN lifecycle_changed_datetime;
    """)

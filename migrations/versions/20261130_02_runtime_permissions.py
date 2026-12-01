"""Grant only application data operations to the optional Compose runtime role.

Native/test clusters without this explicitly bootstrapped deployment role retain
their operator-managed permissions. No roles, records or domain tables are created.
"""

from alembic import op

revision = "20261130_02"
down_revision = "20261130_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Grant CRUD on the three approved tables and readonly migration bookkeeping."""
    op.execute("""DO $permissions$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON public.repo_accounts,
                public.repo_account_authorizations, public.projects TO lighthouse_runtime;
            GRANT SELECT ON public.alembic_version TO lighthouse_runtime;
        END IF;
    END $permissions$""")


def downgrade() -> None:
    """Remove these deployment grants without dropping roles, records or tables."""
    op.execute("""DO $permissions$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            REVOKE SELECT, INSERT, UPDATE, DELETE ON public.repo_accounts,
                public.repo_account_authorizations, public.projects FROM lighthouse_runtime;
            REVOKE SELECT ON public.alembic_version FROM lighthouse_runtime;
        END IF;
    END $permissions$""")

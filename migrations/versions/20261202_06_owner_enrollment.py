"""Add one-shot enrollment ceremony fields to the protected operator journal."""
import sqlalchemy as sa
from alembic import op

revision = "20261202_06"
down_revision = "20261202_05"
branch_labels = None
depends_on = None

TABLE = "owner_operator_operations"
COLUMNS = (
    ("registration_challenge", sa.LargeBinary()),
    ("registration_expires", sa.DateTime(timezone=True)),
    ("registration_attempted", sa.DateTime(timezone=True)),
    ("candidate_id", sa.LargeBinary()),
    ("candidate_key", sa.LargeBinary()),
    ("candidate_count", sa.BigInteger()),
    ("assertion_challenge", sa.LargeBinary()),
    ("assertion_expires", sa.DateTime(timezone=True)),
    ("assertion_attempted", sa.DateTime(timezone=True)),
    ("recovery_code_uid", sa.Uuid()),
)

def upgrade() -> None:
    """Permit only the added ceremony fields and terminal timestamp to change."""
    for name, type_ in COLUMNS:
        op.add_column(TABLE, sa.Column(name, type_), schema="public")
    op.execute("""DO $permissions$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            GRANT UPDATE (registration_challenge, registration_expires, registration_attempted,
                candidate_id, candidate_key, candidate_count, assertion_challenge,
                assertion_expires, assertion_attempted, recovery_code_uid, committed_at)
                ON public.owner_operator_operations TO lighthouse_runtime;
            GRANT INSERT ON public.owner_authenticators TO lighthouse_runtime;
            GRANT UPDATE (revoked_at) ON public.owner_authenticators TO lighthouse_runtime;
        END IF;
    END $permissions$""")

def downgrade() -> None:
    """Do not discard pending/verified credential evidence."""
    op.execute("""DO $owner_history$ BEGIN
        IF EXISTS (SELECT 1 FROM public.owner_operator_operations) THEN
            RAISE EXCEPTION 'Owner enrollment history requires protected recovery';
        END IF;
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            REVOKE UPDATE (committed_at) ON public.owner_operator_operations FROM lighthouse_runtime;
            REVOKE INSERT ON public.owner_authenticators FROM lighthouse_runtime;
            REVOKE UPDATE (revoked_at) ON public.owner_authenticators FROM lighthouse_runtime;
        END IF;
    END $owner_history$""")
    for name, _ in reversed(COLUMNS):
        op.drop_column(TABLE, name, schema="public")

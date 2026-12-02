"""Preserve safe terminal history for known expired Owner operations."""
import sqlalchemy as sa
from alembic import op

revision = "20261202_07"
down_revision = "20261202_06"
branch_labels = None
depends_on = None
_TABLE = "owner_operator_operations"
_INDEX = "ix_owner_operator_single_pending"


def upgrade() -> None:
    """Release the singleton slot only for audited, expired abandonment."""
    op.add_column(_TABLE, sa.Column("abandoned_at", sa.DateTime(timezone=True)), schema="public")
    op.create_check_constraint(op.f("ck_owner_operator_operations_abandon_after_expiry"), _TABLE,
                               "abandoned_at IS NULL OR (abandoned_at >= expires_at AND committed_at IS NULL)",
                               schema="public")
    op.drop_index(_INDEX, table_name=_TABLE, schema="public")
    op.create_index(_INDEX, _TABLE, ["singleton"], unique=True, schema="public",
                    postgresql_where=sa.text("committed_at IS NULL AND abandoned_at IS NULL"))
    op.execute("""DO $privileges$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            GRANT UPDATE (abandoned_at) ON public.owner_operator_operations TO lighthouse_runtime;
        END IF;
    END $privileges$""")


def downgrade() -> None:
    """Refuse to erase retired proof history."""
    op.execute("""DO $history$ BEGIN
        IF EXISTS (SELECT 1 FROM public.owner_operator_operations WHERE abandoned_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Retired operator history cannot be downgraded';
        END IF;
    END $history$""")
    op.drop_index(_INDEX, table_name=_TABLE, schema="public")
    op.create_index(_INDEX, _TABLE, ["singleton"], unique=True, schema="public",
                    postgresql_where=sa.text("committed_at IS NULL"))
    op.drop_constraint(op.f("ck_owner_operator_operations_abandon_after_expiry"), _TABLE,
                       type_="check", schema="public")
    op.drop_column(_TABLE, "abandoned_at", schema="public")

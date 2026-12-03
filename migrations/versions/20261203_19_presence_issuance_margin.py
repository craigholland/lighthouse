"""Apply the Owner-approved issuance margin without discarding rolling charges."""

from alembic import op

revision = "20261203_19"
down_revision = "20261203_17"
branch_labels = depends_on = None


def upgrade() -> None:
    """Raise the shared row bound while preserving all timestamps and identities."""
    op.drop_constraint(op.f("ck_runtime_presence_admission_window"), "runtime_presence_admission",
                       type_="check", schema="public")
    op.create_check_constraint(op.f("ck_runtime_presence_admission_window"), "runtime_presence_admission",
                               "cardinality(accepted) <= 750 AND array_position(accepted, NULL) IS NULL",
                               schema="public")


def downgrade() -> None:
    """Hold incompatible windows rather than deleting or truncating their history."""
    op.execute("""
        DO $hold$ BEGIN
            IF EXISTS (SELECT 1 FROM public.runtime_presence_admission WHERE cardinality(accepted) > 600) THEN
                RAISE EXCEPTION 'Presence issuance charges must be preserved';
            END IF;
        END $hold$;
    """)
    op.drop_constraint(op.f("ck_runtime_presence_admission_window"), "runtime_presence_admission",
                       type_="check", schema="public")
    op.create_check_constraint(op.f("ck_runtime_presence_admission_window"), "runtime_presence_admission",
                               "cardinality(accepted) <= 600 AND array_position(accepted, NULL) IS NULL",
                               schema="public")

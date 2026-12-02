"""Persist bounded protected Owner operator operations."""
import sqlalchemy as sa
from alembic import op

revision = "20261202_05"
down_revision = "20261202_04"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add the journal without provisioning an installation or Owner."""
    op.create_table(
        "owner_operator_operations",
        sa.Column("uid", sa.Uuid(), primary_key=True),
        sa.Column("singleton", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("installation_uid", sa.Uuid(), nullable=False),
        sa.Column("owner_uid", sa.Uuid(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("prior_epoch", sa.BigInteger(), nullable=False),
        sa.Column("next_epoch", sa.BigInteger(), nullable=False),
        sa.Column("system_identifier", sa.Numeric(20, 0), nullable=False),
        sa.Column("database_oid", sa.BigInteger(), nullable=False),
        sa.Column("capability_verifier", sa.LargeBinary(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("singleton", name="singleton_true"),
        sa.CheckConstraint("mode IN ('bootstrap_pending','recovery_pending','security_pending')", name="pending_mode"),
        sa.CheckConstraint(
            "prior_epoch > 0 AND ((mode = 'bootstrap_pending' AND prior_epoch = 1 AND next_epoch = 1)"
            " OR (mode <> 'bootstrap_pending' AND next_epoch - prior_epoch = 1))", name="epoch_step",
        ),
        sa.CheckConstraint(
            "system_identifier BETWEEN 1 AND 18446744073709551615 AND database_oid BETWEEN 1 AND 4294967295",
            name="database_identity",
        ),
        sa.CheckConstraint("octet_length(capability_verifier) = 32", name="verifier_length"),
        sa.CheckConstraint(
            "expires_at > issued_at AND expires_at <= issued_at + INTERVAL '15 minutes'", name="expiry_window",
        ),
        sa.CheckConstraint(
            "committed_at IS NULL OR (committed_at >= issued_at AND committed_at < expires_at)", name="commit_window",
        ),
        schema="public",
    )
    op.create_index("ix_owner_operator_single_pending", "owner_operator_operations", ["singleton"],
                    unique=True, postgresql_where=sa.text("committed_at IS NULL"), schema="public")
    op.execute("""DO $permissions$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            GRANT SELECT, INSERT ON public.owner_operator_operations TO lighthouse_runtime;
        END IF;
    END $permissions$""")


def downgrade() -> None:
    """Preserve verified and unresolved authority history."""
    op.execute("""DO $owner_history$ BEGIN
        IF EXISTS (SELECT 1 FROM public.owner_operator_operations) THEN
            RAISE EXCEPTION 'Owner operator history requires protected recovery';
        END IF;
    END $owner_history$""")
    op.drop_table("owner_operator_operations", schema="public")

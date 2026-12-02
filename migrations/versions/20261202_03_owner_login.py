"""Add independent public-key and one-use Owner login records."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "20261202_03"
down_revision = "20261202_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add storage without enrolling an authenticator or changing any existing data."""
    op.create_table(
        "owner_authenticators",
        sa.Column("uid", UUID(as_uuid=True), primary_key=True),
        sa.Column("owner_uid", UUID(as_uuid=True), nullable=False),
        sa.Column("credential_id", sa.LargeBinary(), nullable=False),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("sign_count", sa.BigInteger(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["owner_uid"], ["public.owners.uid"]),
        sa.UniqueConstraint("credential_id"),
        sa.CheckConstraint("octet_length(credential_id) BETWEEN 1 AND 1024", name="bounded_id"),
        sa.CheckConstraint("octet_length(public_key) BETWEEN 1 AND 4096", name="bounded_key"),
        sa.CheckConstraint("sign_count BETWEEN 0 AND 4294967295", name="counter_range"),
        schema="public",
    )
    op.create_index("ix_owner_authenticators_owner_uid", "owner_authenticators", ["owner_uid"],
                    schema="public")
    op.create_table(
        "owner_login_challenges",
        sa.Column("uid", UUID(as_uuid=True), primary_key=True),
        sa.Column("owner_uid", UUID(as_uuid=True), nullable=False),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("challenge", sa.LargeBinary(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column("attempted_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["owner_uid"], ["public.owners.uid"]),
        sa.CheckConstraint("authority_epoch > 0", name="positive_epoch"),
        sa.CheckConstraint("octet_length(challenge) = 32", name="challenge_length"),
        sa.CheckConstraint("expires_at > issued_at", name="expiry_order"),
        sa.CheckConstraint("consumed_at IS NULL OR consumed_at >= issued_at", name="consumption_order"),
        schema="public",
    )
    op.create_index("ix_owner_login_challenges_owner_time", "owner_login_challenges",
                    ["owner_uid", "issued_at"], schema="public")
    op.execute("""DO $permissions$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            GRANT SELECT ON public.owner_authenticators TO lighthouse_runtime;
            GRANT UPDATE (sign_count) ON public.owner_authenticators TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.owner_login_challenges TO lighthouse_runtime;
            GRANT UPDATE (consumed_at, attempted_at) ON public.owner_login_challenges TO lighthouse_runtime;
        END IF;
    END $permissions$""")


def downgrade() -> None:
    """Refuse to silently discard enrolled or consumed authentication state."""
    op.execute("""DO $owner_history$ BEGIN
        IF EXISTS (SELECT 1 FROM public.owner_authenticators)
            OR EXISTS (SELECT 1 FROM public.owner_login_challenges) THEN
            RAISE EXCEPTION 'Owner authentication history requires protected recovery';
        END IF;
    END $owner_history$""")
    op.drop_table("owner_login_challenges", schema="public")
    op.drop_table("owner_authenticators", schema="public")

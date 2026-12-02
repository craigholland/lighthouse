"""Persist scoped Owner operation verification grants."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "20261202_04"
down_revision = "20261202_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add grant storage without issuing proof or changing existing rows."""
    op.create_table(
        "owner_grants",
        sa.Column("uid", UUID(as_uuid=True), primary_key=True),
        sa.Column("operation_uid", UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("session_uid", UUID(as_uuid=True), nullable=False),
        sa.Column("epoch", sa.BigInteger(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("body_digest", sa.LargeBinary(), nullable=False),
        sa.Column("challenge", sa.LargeBinary(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True)),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.Text()),
        sa.ForeignKeyConstraint(["session_uid"], ["public.owner_sessions.uid"]),
        sa.CheckConstraint("epoch > 0", name="positive_epoch"),
        sa.CheckConstraint("octet_length(body_digest) = 32", name="digest_length"),
        sa.CheckConstraint("octet_length(challenge) = 32", name="challenge_length"),
        sa.CheckConstraint("expires_at > issued_at", name="expiry_order"),
        sa.CheckConstraint("verified_at IS NULL OR attempted_at IS NOT NULL", name="verified_attempt"),
        sa.CheckConstraint("claimed_at IS NULL OR verified_at IS NOT NULL", name="claim_verified"),
        sa.CheckConstraint("outcome IS NULL OR (claimed_at IS NOT NULL AND outcome IN ('succeeded','failed','uncertain'))", name="terminal_claim"),
        schema="public",
    )
    op.create_index("ix_owner_grants_session_time", "owner_grants", ["session_uid", "issued_at"],
                    schema="public")
    op.execute("""DO $permissions$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            GRANT SELECT, INSERT ON public.owner_grants TO lighthouse_runtime;
            GRANT UPDATE (attempted_at, verified_at, claimed_at, outcome)
                ON public.owner_grants TO lighthouse_runtime;
        END IF;
    END $permissions$""")


def downgrade() -> None:
    """Refuse to remove already-issued Owner authority history."""
    op.execute("""DO $owner_history$ BEGIN
        IF EXISTS (SELECT 1 FROM public.owner_grants) THEN
            RAISE EXCEPTION 'Owner grant history requires protected recovery';
        END IF;
    END $owner_history$""")
    op.drop_table("owner_grants", schema="public")

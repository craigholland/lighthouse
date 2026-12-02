"""Add digest-only Owner sessions with one unrevoked session per Owner.

Revision ID: 20261202_02
Revises: 20261202_01
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "20261202_02"
down_revision = "20261202_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Persist Session history without granting identity or digest updates."""
    op.create_table(
        "owner_sessions",
        sa.Column("uid", UUID(as_uuid=True), primary_key=True),
        sa.Column("owner_uid", UUID(as_uuid=True), nullable=False),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("verifier", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("verifier", name="uq_owner_sessions_verifier"),
        sa.ForeignKeyConstraint(["owner_uid"], ["public.owners.uid"],
                                name="fk_owner_sessions_owner_uid_owners"),
        sa.CheckConstraint("authority_epoch > 0", name=op.f("ck_owner_sessions_positive_epoch")),
        sa.CheckConstraint("octet_length(verifier) = 32", name=op.f("ck_owner_sessions_sha256_length")),
        sa.CheckConstraint("last_activity_at >= created_at", name=op.f("ck_owner_sessions_activity_after_issue")),
        sa.CheckConstraint("revoked_at IS NULL OR revoked_at >= created_at",
                           name=op.f("ck_owner_sessions_revocation_after_issue")),
        schema="public",
    )
    op.create_index("uq_owner_sessions_active_owner", "owner_sessions", ["owner_uid"],
                    unique=True, postgresql_where=sa.text("revoked_at IS NULL"), schema="public")
    op.execute("""DO $permissions$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            GRANT SELECT, INSERT ON public.owner_sessions TO lighthouse_runtime;
            GRANT UPDATE (last_activity_at, revoked_at) ON public.owner_sessions TO lighthouse_runtime;
        END IF;
    END $permissions$""")


def downgrade() -> None:
    """Refuse to discard existing Session history via a routine downgrade."""
    op.execute("""DO $owner_history$ BEGIN
        IF EXISTS (SELECT 1 FROM public.owner_sessions) THEN
            RAISE EXCEPTION 'Owner Session history requires the protected recovery procedure';
        END IF;
    END $owner_history$""")
    op.drop_table("owner_sessions", schema="public")

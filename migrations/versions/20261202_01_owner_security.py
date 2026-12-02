"""Add Owner and installation security singletons plus runtime append-only audit.

Revision ID: 20261202_01
Revises: 20261130_02
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "20261202_01"
down_revision = "20261130_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create security tables without provisioning an Owner or rewriting existing data."""
    op.create_table(
        "owners",
        sa.Column("uid", UUID(as_uuid=True), primary_key=True),
        sa.Column("singleton", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("pg_catalog.clock_timestamp()")),
        sa.UniqueConstraint("singleton", name="uq_owners_singleton"),
        sa.CheckConstraint("singleton", name=op.f("ck_owners_singleton_true")),
        schema="public",
    )
    op.create_table(
        "installation_security",
        sa.Column("uid", UUID(as_uuid=True), primary_key=True),
        sa.Column("singleton", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("owner_uid", UUID(as_uuid=True), nullable=False),
        sa.Column("authority_epoch", sa.BigInteger(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["owner_uid"], ["public.owners.uid"],
                                name="fk_installation_security_owner_uid_owners"),
        sa.UniqueConstraint("singleton", name="uq_installation_security_singleton"),
        sa.CheckConstraint("singleton", name=op.f("ck_installation_security_singleton_true")),
        sa.CheckConstraint("authority_epoch > 0", name=op.f("ck_installation_security_positive_epoch")),
        sa.CheckConstraint(
            "mode IN ('uninitialized','bootstrap_pending','security_pending',"
            "'recovery_required','recovery_pending','ready')",
            name=op.f("ck_installation_security_valid_mode"),
        ),
        schema="public",
    )
    op.create_table(
        "audit_events",
        sa.Column("uid", UUID(as_uuid=True), primary_key=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("pg_catalog.clock_timestamp()")),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("actor_uid", UUID(as_uuid=True)),
        sa.Column("target", sa.Text(), nullable=False),
        sa.Column("target_uid", UUID(as_uuid=True)),
        sa.Column("session_uid", UUID(as_uuid=True)),
        sa.Column("operation_uid", UUID(as_uuid=True), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.CheckConstraint("actor IN ('owner','operator','unverified')",
                           name=op.f("ck_audit_events_valid_actor")),
        sa.CheckConstraint(
            "(actor = 'owner' AND actor_uid IS NOT NULL) OR "
            "(actor = 'operator') OR (actor = 'unverified' AND actor_uid IS NULL)",
            name=op.f("ck_audit_events_actor_attribution"),
        ),
        sa.CheckConstraint(
            "outcome IN ('admitted','succeeded','denied','failed','uncertain')",
            name=op.f("ck_audit_events_valid_outcome"),
        ),
        schema="public",
    )
    op.create_index("ix_audit_events_operation_uid", "audit_events", ["operation_uid"],
                    schema="public")
    op.execute("""DO $permissions$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'lighthouse_runtime') THEN
            GRANT SELECT, INSERT ON public.owners TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.installation_security TO lighthouse_runtime;
            GRANT UPDATE (authority_epoch, mode) ON public.installation_security
                TO lighthouse_runtime;
            GRANT SELECT, INSERT ON public.audit_events TO lighthouse_runtime;
        END IF;
    END $permissions$""")


def downgrade() -> None:
    """Prevent a downgrade from silently destroying persisted Owner/audit history."""
    op.execute("""DO $owner_history$ BEGIN
        IF EXISTS (SELECT 1 FROM public.owners)
            OR EXISTS (SELECT 1 FROM public.installation_security)
            OR EXISTS (SELECT 1 FROM public.audit_events) THEN
            RAISE EXCEPTION 'Owner security history requires the protected recovery procedure';
        END IF;
    END $owner_history$""")
    op.drop_table("audit_events", schema="public")
    op.drop_table("installation_security", schema="public")
    op.drop_table("owners", schema="public")

"""Align the per-role partial index with all pending Messages."""

from alembic import op

revision = "20261208_01"
down_revision = "20261207_02"


def upgrade() -> None:
    """Replace the historical empty-attempt index with the full pending index."""
    op.execute("DROP INDEX public.ix_messages_pending_role")
    op.execute("""
        CREATE INDEX ix_messages_pending_role
            ON public.messages (recipient_role_uid, accepted_datetime, uid)
            WHERE status = 'PENDING'
    """)


def downgrade() -> None:
    """Restore the released predicate without modifying journal data."""
    op.execute("DROP INDEX public.ix_messages_pending_role")
    op.execute("""
        CREATE INDEX ix_messages_pending_role
            ON public.messages (recipient_role_uid, accepted_datetime, uid)
            WHERE status = 'PENDING' AND attempts = '[]'::jsonb
    """)

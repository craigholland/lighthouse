"""Add commit-ordered replay revisions to the existing Message journal."""

from alembic import op

revision = "20261207_02"
down_revision = "20261207_01"


def upgrade() -> None:
    """Backfill retained rows deterministically and keep sequence use Node-owned."""
    op.execute("""
        CREATE SEQUENCE public.message_change_revision_seq AS bigint;
        ALTER TABLE public.messages ADD COLUMN change_revision bigint;
        WITH ranked AS (
            SELECT uid, row_number() OVER (ORDER BY accepted_datetime, uid) AS revision
            FROM public.messages
        )
        UPDATE public.messages AS m SET change_revision = ranked.revision FROM ranked WHERE m.uid = ranked.uid;
        SELECT setval('public.message_change_revision_seq',
                      COALESCE((SELECT max(change_revision) FROM public.messages),0) + 1, false);
        ALTER TABLE public.messages ALTER COLUMN change_revision SET NOT NULL,
          ALTER COLUMN change_revision SET DEFAULT nextval('public.message_change_revision_seq');
        ALTER SEQUENCE public.message_change_revision_seq OWNED BY public.messages.change_revision;
        CREATE INDEX ix_messages_project_revision ON public.messages (project_uid, change_revision);
        DO $permissions$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'lighthouse_node') THEN
                GRANT USAGE ON SEQUENCE public.message_change_revision_seq TO lighthouse_node;
                GRANT UPDATE (change_revision) ON public.messages TO lighthouse_node;
            END IF;
        END $permissions$;
    """)


def downgrade() -> None:
    """Remove only the replay revision and its owned index and sequence."""
    op.execute("ALTER TABLE public.messages DROP COLUMN change_revision")

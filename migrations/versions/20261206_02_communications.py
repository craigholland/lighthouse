"""Create persistent role occupancy and the Node-owned communications journal."""

from alembic import op

revision = "20261206_02"
down_revision = "20261206_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create three tables and grant only their explicitly required access."""
    op.execute("""
        CREATE TABLE public.project_roles (
            uid uuid CONSTRAINT pk_project_roles PRIMARY KEY,
            project_uid uuid NOT NULL CONSTRAINT fk_project_roles_project_uid_projects REFERENCES public.projects(uid),
            name text NOT NULL, description text NOT NULL,
            responsibilities text[] NOT NULL, permissions text[] NOT NULL
        );
        CREATE TABLE public.role_assignments (
            uid uuid CONSTRAINT pk_role_assignments PRIMARY KEY,
            project_role_uid uuid NOT NULL CONSTRAINT fk_role_assignments_project_role_uid_project_roles
                REFERENCES public.project_roles(uid),
            runtime_uid uuid NOT NULL CONSTRAINT fk_role_assignments_runtime_uid_agent_runtimes
                REFERENCES public.agent_runtimes(uid),
            assigned_datetime timestamptz NOT NULL, released_datetime timestamptz,
            CONSTRAINT ck_role_assignments_release_order CHECK (released_datetime >= assigned_datetime)
        );
        CREATE UNIQUE INDEX uq_role_assignments_open_role ON public.role_assignments (project_role_uid)
            WHERE released_datetime IS NULL;
        CREATE UNIQUE INDEX uq_role_assignments_open_runtime ON public.role_assignments (runtime_uid)
            WHERE released_datetime IS NULL;
        CREATE TABLE public.messages (
            uid uuid CONSTRAINT pk_messages PRIMARY KEY,
            project_uid uuid NOT NULL CONSTRAINT fk_messages_project_uid_projects REFERENCES public.projects(uid),
            sender_role_uid uuid CONSTRAINT fk_messages_sender_role_uid_project_roles REFERENCES public.project_roles(uid),
            recipient_role_uid uuid CONSTRAINT fk_messages_recipient_role_uid_project_roles REFERENCES public.project_roles(uid),
            content text NOT NULL, created_datetime timestamptz NOT NULL,
            reply_to_uid uuid CONSTRAINT fk_messages_reply_to_uid_messages REFERENCES public.messages(uid),
            status text NOT NULL, accepted_datetime timestamptz NOT NULL,
            delivered_datetime timestamptz, read_datetime timestamptz,
            submission_runtime_uid uuid CONSTRAINT fk_messages_submission_runtime_uid_agent_runtimes
                REFERENCES public.agent_runtimes(uid),
            submission_role_assignment_uid uuid CONSTRAINT fk_messages_submission_role_assignment_uid_role_assignments
                REFERENCES public.role_assignments(uid),
            attempts jsonb NOT NULL, diagnostic text NOT NULL,
            CONSTRAINT ck_messages_participants CHECK (sender_role_uid IS NOT NULL OR recipient_role_uid IS NOT NULL),
            CONSTRAINT ck_messages_content_length CHECK (char_length(content) BETWEEN 1 AND 16384),
            CONSTRAINT ck_messages_milestones CHECK (
                (status = 'PENDING' AND delivered_datetime IS NULL AND read_datetime IS NULL) OR
                (status = 'DELIVERED' AND delivered_datetime IS NOT NULL AND read_datetime IS NULL) OR
                (status = 'READ' AND delivered_datetime IS NOT NULL AND read_datetime IS NOT NULL)
            ),
            CONSTRAINT ck_messages_milestone_order CHECK
                (delivered_datetime >= accepted_datetime AND read_datetime >= delivered_datetime),
            CONSTRAINT ck_messages_attempts_array CHECK (jsonb_typeof(attempts) = 'array')
        );
        CREATE INDEX ix_messages_project_history ON public.messages (project_uid, accepted_datetime, uid);
        CREATE INDEX ix_messages_pending_role ON public.messages (recipient_role_uid, accepted_datetime, uid)
            WHERE status = 'PENDING' AND attempts = '[]'::jsonb;

        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'lighthouse_backend') THEN
                GRANT SELECT, INSERT ON public.project_roles, public.role_assignments TO lighthouse_backend;
            END IF;
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'lighthouse_node') THEN
                GRANT SELECT ON public.project_roles, public.role_assignments TO lighthouse_node;
                GRANT SELECT, INSERT ON public.messages TO lighthouse_node;
                GRANT UPDATE (status, delivered_datetime, read_datetime, attempts, diagnostic)
                    ON public.messages TO lighthouse_node;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    """Remove the added tables in reverse dependency order."""
    op.drop_table("messages", schema="public")
    op.drop_table("role_assignments", schema="public")
    op.drop_table("project_roles", schema="public")

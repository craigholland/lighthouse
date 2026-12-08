"""Add registry/public credential authority and separate application grants."""

import sqlalchemy as sa
from alembic import op

revision = "20261206_01"
down_revision = "20261130_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Backfill Project activity and create the approved registry tables."""
    op.add_column("projects", sa.Column("state", sa.Text(), nullable=False, server_default="ACTIVE"), schema="public")
    op.create_check_constraint(op.f("ck_projects_state"), "projects",
                               "state IN ('ACTIVE', 'INACTIVE')", schema="public")
    op.execute("""
        CREATE TABLE public.machines (
            uid uuid CONSTRAINT pk_machines PRIMARY KEY, name text NOT NULL
        );
        CREATE UNIQUE INDEX uq_machines_single_local ON public.machines ((true));
        CREATE TABLE public.nodes (
            uid uuid CONSTRAINT pk_nodes PRIMARY KEY,
            machine_uid uuid NOT NULL CONSTRAINT fk_nodes_machine_uid_machines REFERENCES public.machines(uid),
            desired_mode text NOT NULL DEFAULT 'ENABLED'
                CONSTRAINT ck_nodes_desired_mode CHECK (desired_mode IN ('ENABLED', 'SUSPENDED'))
        );
        CREATE UNIQUE INDEX uq_nodes_single_local ON public.nodes ((true));
        CREATE TABLE public.agents (
            uid uuid CONSTRAINT pk_agents PRIMARY KEY, name text NOT NULL, description text NOT NULL
        );
        CREATE TABLE public.agent_runtimes (
            uid uuid CONSTRAINT pk_agent_runtimes PRIMARY KEY,
            agent_uid uuid NOT NULL CONSTRAINT fk_agent_runtimes_agent_uid_agents REFERENCES public.agents(uid),
            node_uid uuid NOT NULL CONSTRAINT fk_agent_runtimes_node_uid_nodes REFERENCES public.nodes(uid),
            name text NOT NULL, integration_key text NOT NULL,
            lifecycle text NOT NULL
                CONSTRAINT ck_agent_runtimes_lifecycle CHECK (lifecycle IN ('ENABLED', 'SUSPENDED', 'RETIRED')),
            credential_ref uuid
        );
        CREATE TABLE public.runtime_credentials (
            uid uuid CONSTRAINT pk_runtime_credentials PRIMARY KEY,
            runtime_uid uuid NOT NULL CONSTRAINT fk_runtime_credentials_runtime_uid_agent_runtimes
                REFERENCES public.agent_runtimes(uid),
            public_key bytea NOT NULL, created_datetime timestamptz NOT NULL,
            saved_datetime timestamptz, revoked_datetime timestamptz, last_proven_datetime timestamptz,
            CONSTRAINT uq_runtime_credentials_uid_runtime_uid UNIQUE (uid, runtime_uid)
        );
        CREATE UNIQUE INDEX uq_runtime_credentials_unrevoked ON public.runtime_credentials (runtime_uid)
            WHERE revoked_datetime IS NULL;
        ALTER TABLE public.agent_runtimes ADD CONSTRAINT fk_agent_runtimes_current_credential
            FOREIGN KEY (credential_ref, uid) REFERENCES public.runtime_credentials (uid, runtime_uid);
        CREATE TABLE public.administrative_audits (
            uid uuid CONSTRAINT pk_administrative_audits PRIMARY KEY,
            action text NOT NULL, actor text NOT NULL, resource_uid uuid NOT NULL,
            created_datetime timestamptz NOT NULL, detail text NOT NULL
        );
    """)
    op.execute("""
        DO $permissions$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lighthouse_runtime') THEN
                REVOKE SELECT, INSERT, UPDATE, DELETE ON public.repo_accounts,
                    public.repo_account_authorizations, public.projects FROM lighthouse_runtime;
                REVOKE SELECT ON public.alembic_version FROM lighthouse_runtime;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lighthouse_backend') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON public.repo_accounts,
                    public.repo_account_authorizations, public.projects TO lighthouse_backend;
                GRANT SELECT ON public.alembic_version TO lighthouse_backend;
                GRANT SELECT, INSERT ON public.machines, public.agents, public.agent_runtimes TO lighthouse_backend;
                GRANT SELECT ON public.nodes, public.runtime_credentials TO lighthouse_backend;
                GRANT INSERT (uid, machine_uid) ON public.nodes TO lighthouse_backend;
                GRANT INSERT (uid, runtime_uid, public_key, created_datetime, saved_datetime, revoked_datetime)
                    ON public.runtime_credentials TO lighthouse_backend;
                GRANT UPDATE (name, integration_key, lifecycle, credential_ref)
                    ON public.agent_runtimes TO lighthouse_backend;
                GRANT UPDATE (saved_datetime, revoked_datetime) ON public.runtime_credentials TO lighthouse_backend;
                GRANT INSERT ON public.administrative_audits TO lighthouse_backend;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lighthouse_node') THEN
                GRANT SELECT ON public.alembic_version, public.machines, public.nodes, public.agents,
                    public.agent_runtimes, public.runtime_credentials TO lighthouse_node;
                GRANT SELECT (uid, state) ON public.projects TO lighthouse_node;
                GRANT UPDATE (desired_mode) ON public.nodes TO lighthouse_node;
                GRANT UPDATE (last_proven_datetime) ON public.runtime_credentials TO lighthouse_node;
                GRANT INSERT ON public.administrative_audits TO lighthouse_node;
            END IF;
        END $permissions$;
    """)


def downgrade() -> None:
    """Remove this increment's schema and restore the previous revision's grants."""
    op.execute("""
        DO $permissions$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lighthouse_backend') THEN
                REVOKE SELECT, INSERT, UPDATE, DELETE ON public.repo_accounts,
                    public.repo_account_authorizations, public.projects FROM lighthouse_backend;
                REVOKE SELECT ON public.alembic_version FROM lighthouse_backend;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lighthouse_node') THEN
                REVOKE SELECT ON public.alembic_version FROM lighthouse_node;
                REVOKE SELECT (uid, state) ON public.projects FROM lighthouse_node;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lighthouse_runtime') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON public.repo_accounts,
                    public.repo_account_authorizations, public.projects TO lighthouse_runtime;
                GRANT SELECT ON public.alembic_version TO lighthouse_runtime;
            END IF;
        END $permissions$;
        ALTER TABLE public.agent_runtimes DROP CONSTRAINT fk_agent_runtimes_current_credential;
        DROP TABLE public.administrative_audits, public.runtime_credentials, public.agent_runtimes,
            public.agents, public.nodes, public.machines;
    """)
    op.drop_constraint(op.f("ck_projects_state"), "projects", type_="check", schema="public")
    op.drop_column("projects", "state", schema="public")

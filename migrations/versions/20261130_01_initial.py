"""Provision the three approved PostgreSQL entities without importing live mappings."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261130_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create frozen native UUID/BIGINT schemas; UUID generation stays in services."""
    op.create_table("repo_accounts",
        sa.Column("uid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("github_id", sa.BigInteger(), nullable=False),
        sa.Column("login", sa.Text(), nullable=False),
        sa.Column("account_type", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("uid", name=op.f("pk_repo_accounts")),
        sa.UniqueConstraint("github_id", name=op.f("uq_repo_accounts_github_id")),
        sa.CheckConstraint("github_id > 0", name=op.f("ck_repo_accounts_positive_github_id")),
        sa.CheckConstraint("account_type IN ('user', 'organization')", name=op.f("ck_repo_accounts_account_type")), schema="public")
    op.create_table("repo_account_authorizations",
        sa.Column("uid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("repo_account_uid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("github_user_id", sa.BigInteger(), nullable=False),
        sa.Column("github_app_id", sa.BigInteger(), nullable=False),
        sa.Column("installation_id", sa.BigInteger(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("credential_key", sa.Text(), nullable=False),
        sa.Column("authorized_at", sa.Double(), nullable=False),
        sa.Column("refresh_state", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("uid", name=op.f("pk_repo_account_authorizations")),
        sa.ForeignKeyConstraint(["repo_account_uid"], ["public.repo_accounts.uid"], name=op.f("fk_repo_account_authorizations_repo_account_uid_repo_accounts")),
        sa.UniqueConstraint("repo_account_uid", name=op.f("uq_repo_account_authorizations_repo_account_uid")),
        sa.UniqueConstraint("credential_key", name=op.f("uq_repo_account_authorizations_credential_key")),
        sa.CheckConstraint("github_user_id > 0 AND github_app_id > 0 AND installation_id > 0", name=op.f("ck_repo_account_authorizations_positive_provider_ids")),
        sa.CheckConstraint("refresh_state IN ('ready', 'refreshing', 'attention')", name=op.f("ck_repo_account_authorizations_refresh_state")), schema="public")
    op.create_table("projects",
        sa.Column("uid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("repo_account_uid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("github_repository_id", sa.BigInteger(), nullable=False),
        sa.Column("github_repository", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("uid", name=op.f("pk_projects")),
        sa.ForeignKeyConstraint(["repo_account_uid"], ["public.repo_accounts.uid"], name=op.f("fk_projects_repo_account_uid_repo_accounts")),
        sa.UniqueConstraint("github_repository_id", name=op.f("uq_projects_github_repository_id")),
        sa.CheckConstraint("github_repository_id > 0", name=op.f("ck_projects_positive_repository_id")), schema="public")
    op.create_index("ix_projects_repo_account_uid", "projects", ["repo_account_uid"], schema="public")


def downgrade() -> None:
    """Remove this initial schema, deliberately destroying its data if explicitly run.

    Intended for disposable integration databases or a separately authorized clean
    teardown. Ordinary startup and application operations never invoke downgrades.
    """
    op.drop_index("ix_projects_repo_account_uid", table_name="projects", schema="public")
    op.drop_table("projects", schema="public")
    op.drop_table("repo_account_authorizations", schema="public")
    op.drop_table("repo_accounts", schema="public")

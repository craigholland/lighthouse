"""Collect infrastructure ORM mappings for Alembic metadata inspection."""

from src.backend.infrastructure.database.models.authorization_binding_record import AuthorizationBindingRecord
from src.backend.infrastructure.database.models.project_record import ProjectRecord
from src.backend.infrastructure.database.models.repo_account_record import RepoAccountRecord

from src.backend.infrastructure.database.models import communication_records, registry_records  # Alembic metadata registration

__all__ = ["AuthorizationBindingRecord", "ProjectRecord", "RepoAccountRecord"]

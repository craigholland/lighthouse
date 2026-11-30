"""Map repository-owner metadata without importing services or provider clients."""

from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, Text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class RepoAccountRecord(Base):
    """Persistence representation translated to a native RepoAccount by its repository."""

    __tablename__ = "repo_accounts"
    __table_args__ = (
        CheckConstraint("github_id > 0", name="positive_github_id"),
        CheckConstraint("account_type IN ('user', 'organization')", name="account_type"),
    )
    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    github_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    login: Mapped[str] = mapped_column(Text)
    account_type: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)

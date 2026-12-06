"""Map permanent repository associations and editable Project descriptions."""

from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class ProjectRecord(Base):
    """Database representation only; application-owned UUIDs have no server default."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("github_repository_id > 0", name="positive_repository_id"),
        CheckConstraint("state IN ('ACTIVE', 'INACTIVE')", name="state"),
    )
    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    repo_account_uid: Mapped[UUID] = mapped_column(ForeignKey("repo_accounts.uid"), index=True)
    github_repository_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    github_repository: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="ACTIVE")

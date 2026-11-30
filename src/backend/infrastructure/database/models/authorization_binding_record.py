"""Map non-secret authorization references and durable refresh transitions."""

from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, Double, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class AuthorizationBindingRecord(Base):
    """One independently identified authorization association per registered owner."""

    __tablename__ = "repo_account_authorizations"
    __table_args__ = (
        CheckConstraint("github_user_id > 0 AND github_app_id > 0 AND installation_id > 0", name="positive_provider_ids"),
        CheckConstraint("refresh_state IN ('ready', 'refreshing', 'attention')", name="refresh_state"),
    )
    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    repo_account_uid: Mapped[UUID] = mapped_column(ForeignKey("repo_accounts.uid"), unique=True)
    github_user_id: Mapped[int] = mapped_column(BigInteger)
    github_app_id: Mapped[int] = mapped_column(BigInteger)
    installation_id: Mapped[int] = mapped_column(BigInteger)
    client_id: Mapped[str] = mapped_column(Text)
    credential_key: Mapped[str] = mapped_column(Text, unique=True)
    authorized_at: Mapped[float] = mapped_column(Double)
    refresh_state: Mapped[str] = mapped_column(Text)

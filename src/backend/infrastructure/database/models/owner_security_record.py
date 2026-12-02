"""PostgreSQL mappings for Owner identity and the singleton installation guard."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Text, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class OwnerRecord(Base):
    """Persist the one verified application Owner independently of GitHub accounts."""

    __tablename__ = "owners"
    __table_args__ = (CheckConstraint("singleton", name="singleton_true"),)

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    singleton: Mapped[bool] = mapped_column(Boolean, unique=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("pg_catalog.clock_timestamp()"),
    )


class InstallationSecurityRecord(Base):
    """Hold the authority epoch and mode under a single conflicting row lock."""

    __tablename__ = "installation_security"
    __table_args__ = (
        CheckConstraint("singleton", name="singleton_true"),
        CheckConstraint("authority_epoch > 0", name="positive_epoch"),
        CheckConstraint(
            "mode IN ('uninitialized','bootstrap_pending','security_pending',"
            "'recovery_required','recovery_pending','ready')",
            name="valid_mode",
        ),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    singleton: Mapped[bool] = mapped_column(Boolean, unique=True, server_default=text("true"))
    owner_uid: Mapped[UUID] = mapped_column(ForeignKey("owners.uid"))
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    mode: Mapped[str] = mapped_column(Text)

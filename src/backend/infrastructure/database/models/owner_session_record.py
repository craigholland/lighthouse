"""PostgreSQL Old/active Owner session history and one-unrevoked constraint."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class OwnerSessionRecord(Base):
    """Store only a digest of the random bearer, never the original token."""

    __tablename__ = "owner_sessions"
    __table_args__ = (
        CheckConstraint("authority_epoch > 0", name="positive_epoch"),
        CheckConstraint("octet_length(verifier) = 32", name="sha256_length"),
        CheckConstraint("last_activity_at >= created_at", name="activity_after_issue"),
        CheckConstraint("revoked_at IS NULL OR revoked_at >= created_at", name="revocation_after_issue"),
        Index("uq_owner_sessions_active_owner", "owner_uid", unique=True,
              postgresql_where=text("revoked_at IS NULL")),
    )

    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    owner_uid: Mapped[UUID] = mapped_column(ForeignKey("owners.uid"))
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    verifier: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

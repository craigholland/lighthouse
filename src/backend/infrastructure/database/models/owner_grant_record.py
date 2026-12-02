"""Durable exact-request Owner verification grants."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, Text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class OwnerGrantRecord(Base):
    """Store each proof, one verification attempt, claim and terminal outcome."""

    __tablename__ = "owner_grants"
    __table_args__ = (
        CheckConstraint("epoch > 0", name="positive_epoch"),
        CheckConstraint("octet_length(body_digest) = 32", name="digest_length"),
        CheckConstraint("octet_length(challenge) = 32", name="challenge_length"),
        CheckConstraint("expires_at > issued_at", name="expiry_order"),
        CheckConstraint("verified_at IS NULL OR attempted_at IS NOT NULL", name="verified_attempt"),
        CheckConstraint("claimed_at IS NULL OR verified_at IS NOT NULL", name="claim_verified"),
        CheckConstraint("outcome IS NULL OR (claimed_at IS NOT NULL AND "
                        "outcome IN ('succeeded','failed','uncertain'))", name="terminal_claim"),
        Index("ix_owner_grants_session_time", "session_uid", "issued_at"),
    )
    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    operation_uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), unique=True)
    session_uid: Mapped[UUID] = mapped_column(ForeignKey("owner_sessions.uid"))
    epoch: Mapped[int] = mapped_column(BigInteger)
    method: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text)
    body_digest: Mapped[bytes] = mapped_column(LargeBinary)
    challenge: Mapped[bytes] = mapped_column(LargeBinary)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(Text)

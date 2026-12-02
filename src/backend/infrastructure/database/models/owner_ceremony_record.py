"""PostgreSQL records for Owner public keys and bounded login challenges."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, LargeBinary
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class OwnerAuthenticatorRecord(Base):
    """Preserve an enrolled authenticator independently of Owner Session history."""

    __tablename__ = "owner_authenticators"
    __table_args__ = (
        CheckConstraint("octet_length(credential_id) BETWEEN 1 AND 1024", name="bounded_id"),
        CheckConstraint("octet_length(public_key) BETWEEN 1 AND 4096", name="bounded_key"),
        CheckConstraint("sign_count BETWEEN 0 AND 4294967295", name="counter_range"),
    )
    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    owner_uid: Mapped[UUID] = mapped_column(ForeignKey("owners.uid"), index=True)
    credential_id: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(BigInteger)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OwnerLoginChallengeRecord(Base):
    """Persist login proof state independently of process lifetime."""

    __tablename__ = "owner_login_challenges"
    __table_args__ = (
        CheckConstraint("authority_epoch > 0", name="positive_epoch"),
        CheckConstraint("octet_length(challenge) = 32", name="challenge_length"),
        CheckConstraint("expires_at > issued_at", name="expiry_order"),
        CheckConstraint("consumed_at IS NULL OR consumed_at >= issued_at", name="consumption_order"),
        Index("ix_owner_login_challenges_owner_time", "owner_uid", "issued_at"),
    )
    uid: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True)
    owner_uid: Mapped[UUID] = mapped_column(ForeignKey("owners.uid"))
    authority_epoch: Mapped[int] = mapped_column(BigInteger)
    challenge: Mapped[bytes] = mapped_column(LargeBinary)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

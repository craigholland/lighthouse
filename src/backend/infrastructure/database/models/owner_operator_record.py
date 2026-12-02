"""PostgreSQL mapping for the durable local operator journal."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Index, LargeBinary, Numeric, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class OwnerOperatorRecord(Base):
    """Pin immutable authority before seeking an external authenticator proof."""

    __tablename__ = "owner_operator_operations"
    __table_args__ = (
        CheckConstraint("singleton", name="singleton_true"),
        CheckConstraint("mode IN ('bootstrap_pending','recovery_pending','security_pending')", name="pending_mode"),
        CheckConstraint(
            "prior_epoch > 0 AND ((mode = 'bootstrap_pending' AND prior_epoch = 1 AND next_epoch = 1)"
            " OR (mode <> 'bootstrap_pending' AND next_epoch - prior_epoch = 1))", name="epoch_step",
        ),
        CheckConstraint(
            "system_identifier BETWEEN 1 AND 18446744073709551615 AND database_oid BETWEEN 1 AND 4294967295",
            name="database_identity",
        ),
        CheckConstraint("octet_length(capability_verifier) = 32", name="verifier_length"),
        CheckConstraint(
            "expires_at > issued_at AND expires_at <= issued_at + INTERVAL '15 minutes'", name="expiry_window",
        ),
        CheckConstraint(
            "committed_at IS NULL OR (committed_at >= issued_at AND committed_at < expires_at)", name="commit_window",
        ),
        CheckConstraint(
            "abandoned_at IS NULL OR (abandoned_at >= expires_at AND committed_at IS NULL)",
            name="abandon_after_expiry",
        ),
        Index("ix_owner_operator_single_pending", "singleton", unique=True,
              postgresql_where=text("committed_at IS NULL AND abandoned_at IS NULL")),
    )

    uid: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    singleton: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    installation_uid: Mapped[UUID] = mapped_column(Uuid)
    owner_uid: Mapped[UUID] = mapped_column(Uuid)
    mode: Mapped[str] = mapped_column(Text)
    prior_epoch: Mapped[int] = mapped_column(BigInteger)
    next_epoch: Mapped[int] = mapped_column(BigInteger)
    system_identifier: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    database_oid: Mapped[int] = mapped_column(BigInteger)
    capability_verifier: Mapped[bytes] = mapped_column(LargeBinary)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    registration_challenge: Mapped[bytes | None] = mapped_column(LargeBinary)
    registration_expires: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    registration_attempted: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    candidate_id: Mapped[bytes | None] = mapped_column(LargeBinary)
    candidate_key: Mapped[bytes | None] = mapped_column(LargeBinary)
    candidate_count: Mapped[int | None] = mapped_column(BigInteger)
    assertion_challenge: Mapped[bytes | None] = mapped_column(LargeBinary)
    assertion_expires: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assertion_attempted: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recovery_code_uid: Mapped[UUID | None] = mapped_column(Uuid)
    abandoned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

"""Map the three MVP-04 communications tables without startup DDL."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.backend.infrastructure.database.sqlalchemy.base import Base


class ProjectRoleRecord(Base):
    """Retain Backend-owned role definitions independently of occupancy."""

    __tablename__ = "project_roles"

    uid: Mapped[UUID] = mapped_column(primary_key=True)
    project_uid: Mapped[UUID] = mapped_column(ForeignKey("projects.uid"))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    responsibilities: Mapped[list[str]] = mapped_column(ARRAY(Text))
    permissions: Mapped[list[str]] = mapped_column(ARRAY(Text))


class RoleAssignmentRecord(Base):
    """Retain open and closed occupancy, with one open assignment per side."""

    __tablename__ = "role_assignments"
    __table_args__ = (
        Index("uq_role_assignments_open_role", "project_role_uid", unique=True,
              postgresql_where=text("released_datetime IS NULL")),
        Index("uq_role_assignments_open_runtime", "runtime_uid", unique=True,
              postgresql_where=text("released_datetime IS NULL")),
        CheckConstraint("released_datetime >= assigned_datetime", name="release_order"),
    )

    uid: Mapped[UUID] = mapped_column(primary_key=True)
    project_role_uid: Mapped[UUID] = mapped_column(ForeignKey("project_roles.uid"))
    runtime_uid: Mapped[UUID] = mapped_column(ForeignKey("agent_runtimes.uid"))
    assigned_datetime: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    released_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MessageRecord(Base):
    """Retain immutable Message data and Node-owned mutable Envelope evidence."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("sender_role_uid IS NOT NULL OR recipient_role_uid IS NOT NULL", name="participants"),
        CheckConstraint("char_length(content) BETWEEN 1 AND 16384", name="content_length"),
        CheckConstraint(
            "(status = 'PENDING' AND delivered_datetime IS NULL AND read_datetime IS NULL) OR "
            "(status = 'DELIVERED' AND delivered_datetime IS NOT NULL AND read_datetime IS NULL) OR "
            "(status = 'READ' AND delivered_datetime IS NOT NULL AND read_datetime IS NOT NULL)",
            name="milestones",
        ),
        CheckConstraint("delivered_datetime >= accepted_datetime AND read_datetime >= delivered_datetime",
                        name="milestone_order"),
        CheckConstraint("jsonb_typeof(attempts) = 'array'", name="attempts_array"),
        Index("ix_messages_project_revision", "project_uid", "change_revision"),
        Index("ix_messages_project_history", "project_uid", "accepted_datetime", "uid"),
        Index("ix_messages_pending_role", "recipient_role_uid", "accepted_datetime", "uid",
              postgresql_where=text("status = 'PENDING' AND attempts = '[]'::jsonb")),
    )

    uid: Mapped[UUID] = mapped_column(primary_key=True)
    project_uid: Mapped[UUID] = mapped_column(ForeignKey("projects.uid"))
    sender_role_uid: Mapped[UUID | None] = mapped_column(ForeignKey("project_roles.uid"))
    recipient_role_uid: Mapped[UUID | None] = mapped_column(ForeignKey("project_roles.uid"))
    content: Mapped[str] = mapped_column(Text)
    created_datetime: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reply_to_uid: Mapped[UUID | None] = mapped_column(ForeignKey("messages.uid"))
    status: Mapped[str] = mapped_column(Text)
    accepted_datetime: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delivered_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submission_runtime_uid: Mapped[UUID | None] = mapped_column(ForeignKey("agent_runtimes.uid"))
    submission_role_assignment_uid: Mapped[UUID | None] = mapped_column(ForeignKey("role_assignments.uid"))
    attempts: Mapped[list[dict[str, object]]] = mapped_column(JSONB)
    diagnostic: Mapped[str] = mapped_column(Text)
    change_revision: Mapped[int] = mapped_column(BigInteger, server_default=text("nextval('public.message_change_revision_seq'::regclass)"))

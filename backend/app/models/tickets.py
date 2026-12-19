"""IT Service Desk ORM models: support_tickets, ticket_comments, and ticket_events."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.identity import User


class SupportTicket(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Enterprise IT Service Desk support ticket."""

    __tablename__ = "support_tickets"
    __table_args__ = (
        CheckConstraint(
            "char_length(btrim(title)) BETWEEN 5 AND 200",
            name="title_length",
        ),
        CheckConstraint(
            "char_length(btrim(description)) >= 10",
            name="description_length",
        ),
        CheckConstraint(
            "category IN ('hardware', 'software', 'network', 'account_access', 'email', 'other')",
            name="category_valid",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')",
            name="priority_valid",
        ),
        CheckConstraint(
            "status IN ('open', 'assigned', 'in_progress', "
            "'waiting_for_employee', 'resolved', 'closed')",
            name="status_valid",
        ),
        CheckConstraint(
            "source IN ('web', 'assistant')",
            name="source_valid",
        ),
        Index("ix_support_tickets_requester_status", "requester_id", "status"),
        Index("ix_support_tickets_assignee_status", "assignee_id", "status"),
        Index(
            "ix_support_tickets_status_priority_created",
            "status",
            "priority",
            "created_at",
        ),
    )

    ticket_number: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), nullable=False, unique=True
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'open'")
    )
    source: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'web'")
    )
    ai_suggestion: Mapped[str | None] = mapped_column(Text, nullable=True)
    workflow_execution_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        Text, nullable=True, unique=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    requester: Mapped[User] = relationship(foreign_keys=[requester_id])
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id])
    comments: Mapped[list["TicketComment"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
    )
    events: Mapped[list["TicketEvent"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
    )


class TicketComment(UUIDPrimaryKeyMixin, Base):
    """Public or internal IT comment on a support ticket."""

    __tablename__ = "ticket_comments"
    __table_args__ = (
        CheckConstraint("char_length(btrim(body)) >= 1", name="body_non_empty"),
        Index("ix_ticket_comments_ticket_created", "ticket_id", "created_at"),
    )

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("support_tickets.id", ondelete="CASCADE"),
        nullable=False,
    )
    author_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    ticket: Mapped[SupportTicket] = relationship(back_populates="comments")
    author: Mapped[User] = relationship(foreign_keys=[author_id])


class TicketEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only immutable timeline event for a support ticket."""

    __tablename__ = "ticket_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('created', 'status_changed', 'assigned', "
            "'priority_changed', 'commented', 'ai_suggested')",
            name="event_type_valid",
        ),
        Index("ix_ticket_events_ticket_created", "ticket_id", "created_at"),
    )

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("support_tickets.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    from_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    to_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    ticket: Mapped[SupportTicket] = relationship(back_populates="events")
    actor: Mapped[User | None] = relationship(foreign_keys=[actor_id])

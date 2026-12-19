"""Phase 5.1 ORM models: conversations, messages, workflows, tools, and access requests."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.identity import User


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User-owned AI Assistant conversation thread."""

    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_user_updated", "user_id", "updated_at"),
        Index("ix_conversations_created_at", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    title: Mapped[str | None] = mapped_column(Text, nullable=True)

    owner: Mapped[User] = relationship(foreign_keys=[user_id])
    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
    )
    workflow_executions: Mapped[list["WorkflowExecution"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
    )


class Message(UUIDPrimaryKeyMixin, Base):
    """Immutable conversation message with optional structured RAG citation metadata."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant', 'system')", name="role_valid"),
        CheckConstraint("char_length(btrim(content)) >= 1", name="content_non_empty"),
        Index("ix_messages_conversation_created", "conversation_id", "created_at"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    citations_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class WorkflowExecution(UUIDPrimaryKeyMixin, Base):
    """Stateful multi-agent workflow execution record with per-actor idempotency."""

    __tablename__ = "workflow_executions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'awaiting_approval', "
            "'completed', 'failed', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint(
            "char_length(btrim(idempotency_key)) >= 1",
            name="idempotency_key_non_empty",
        ),
        CheckConstraint(
            "error_code IS NULL OR char_length(error_code) <= 64",
            name="error_code_length",
        ),
        UniqueConstraint(
            "actor_user_id",
            "idempotency_key",
            name="uq_workflow_executions_actor_idempotency",
        ),
        Index("ix_workflow_executions_conversation_started", "conversation_id", "started_at"),
        Index("ix_workflow_executions_actor_status", "actor_user_id", "status"),
        Index("ix_workflow_executions_status", "status"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    selected_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)

    conversation: Mapped[Conversation] = relationship(
        back_populates="workflow_executions"
    )
    actor: Mapped[User] = relationship(foreign_keys=[actor_user_id])
    tool_executions: Mapped[list["ToolExecution"]] = relationship(
        back_populates="workflow_execution",
        cascade="all, delete-orphan",
    )


class ToolExecution(UUIDPrimaryKeyMixin, Base):
    """Tool Gateway invocation record bound to a WorkflowExecution."""

    __tablename__ = "tool_executions"
    __table_args__ = (
        CheckConstraint(
            "char_length(btrim(agent_name)) >= 1", name="agent_name_non_empty"
        ),
        CheckConstraint(
            "char_length(btrim(tool_name)) >= 1", name="tool_name_non_empty"
        ),
        CheckConstraint(
            "outcome IN ('pending', 'succeeded', 'denied', 'failed')",
            name="outcome_valid",
        ),
        CheckConstraint(
            "char_length(btrim(idempotency_key)) >= 1",
            name="idempotency_key_non_empty",
        ),
        CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name="latency_non_negative",
        ),
        UniqueConstraint(
            "workflow_execution_id",
            "idempotency_key",
            name="uq_tool_executions_workflow_idempotency",
        ),
        Index("ix_tool_executions_workflow_created", "workflow_execution_id", "created_at"),
        Index("ix_tool_executions_tool_outcome", "tool_name", "outcome"),
    )

    workflow_execution_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("workflow_executions.id", ondelete="CASCADE"),
        nullable=False,
    )
    agent_name: Mapped[str] = mapped_column(Text, nullable=False)
    tool_name: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    workflow_execution: Mapped[WorkflowExecution] = relationship(
        back_populates="tool_executions"
    )


class AccessRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Pending-only access request foundation for future Access Request Agent."""

    __tablename__ = "access_requests"
    __table_args__ = (
        CheckConstraint(
            "char_length(btrim(resource_identifier)) >= 1",
            name="resource_identifier_non_empty",
        ),
        CheckConstraint(
            "requested_access_level IN ('read', 'write', 'admin')",
            name="requested_access_level_valid",
        ),
        CheckConstraint(
            "char_length(btrim(business_justification)) >= 1",
            name="business_justification_non_empty",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired', "
            "'execution_pending', 'executed', 'execution_failed')",
            name="status_valid",
        ),
        CheckConstraint(
            "char_length(btrim(idempotency_key)) >= 1",
            name="idempotency_key_non_empty",
        ),
        CheckConstraint(
            "parameter_hash IS NULL OR char_length(parameter_hash) = 64",
            name="parameter_hash_sha256",
        ),
        UniqueConstraint(
            "requester_user_id",
            "idempotency_key",
            name="uq_access_requests_requester_idempotency",
        ),
        Index("ix_access_requests_requester_status", "requester_user_id", "status"),
        Index("ix_access_requests_created_at", "created_at"),
        Index(
            "ix_access_requests_pending_expires",
            "expires_at",
            postgresql_where=text("status = 'pending' AND expires_at IS NOT NULL"),
        ),
    )

    requester_user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    workflow_execution_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("workflow_executions.id", ondelete="SET NULL"),
        nullable=True,
    )
    resource_identifier: Mapped[str] = mapped_column(Text, nullable=False)
    requested_access_level: Mapped[str] = mapped_column(Text, nullable=False)
    business_justification: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    parameter_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    executed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    requester: Mapped[User] = relationship(foreign_keys=[requester_user_id])


class ApprovalRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Assigned human approval task bound to an AccessRequest and parameter_hash."""

    __tablename__ = "approval_requests"
    __table_args__ = (
        CheckConstraint(
            "approver_strategy IN ('direct_manager', 'department_head', 'admin')",
            name="approver_strategy_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired')",
            name="status_valid",
        ),
        CheckConstraint("char_length(parameter_hash) = 64", name="parameter_hash_sha256"),
        Index(
            "ix_approval_requests_approver_pending",
            "assigned_approver_id",
            "expires_at",
            postgresql_where=text("status = 'pending'"),
        ),
        Index(
            "ix_approval_requests_pending_expires",
            "expires_at",
            postgresql_where=text("status = 'pending'"),
        ),
    )

    access_request_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("access_requests.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    assigned_approver_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approver_strategy: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    parameter_hash: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    access_request: Mapped[AccessRequest] = relationship(
        foreign_keys=[access_request_id]
    )
    assigned_approver: Mapped[User] = relationship(foreign_keys=[assigned_approver_id])


class ApprovalDecision(UUIDPrimaryKeyMixin, Base):
    """Append-only human approval/rejection decision bound to parameter_hash."""

    __tablename__ = "approval_decisions"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('approved', 'rejected')",
            name="decision_valid",
        ),
        CheckConstraint(
            "char_length(btrim(reason)) >= 3",
            name="reason_non_empty",
        ),
        CheckConstraint("char_length(parameter_hash) = 64", name="parameter_hash_sha256"),
        CheckConstraint(
            "char_length(btrim(idempotency_key)) >= 1",
            name="idempotency_key_non_empty",
        ),
        UniqueConstraint(
            "actor_user_id",
            "idempotency_key",
            name="uq_approval_decisions_actor_idempotency",
        ),
        Index("ix_approval_decisions_actor_created", "actor_user_id", "created_at"),
    )

    approval_request_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("approval_requests.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    parameter_hash: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    approval_request: Mapped[ApprovalRequest] = relationship(
        foreign_keys=[approval_request_id]
    )
    actor: Mapped[User] = relationship(foreign_keys=[actor_user_id])


class AccessGrant(UUIDPrimaryKeyMixin, Base):
    """Governed access grant created only after validated ApprovalDecision."""

    __tablename__ = "access_grants"
    __table_args__ = (
        CheckConstraint(
            "access_level IN ('read', 'write', 'admin')",
            name="access_level_valid",
        ),
        CheckConstraint(
            "status IN ('active', 'revoked', 'expired')",
            name="status_valid",
        ),
        Index("ix_access_grants_user_status", "user_id", "status"),
    )

    access_request_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("access_requests.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    approval_decision_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("approval_decisions.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    resource_identifier: Mapped[str] = mapped_column(Text, nullable=False)
    access_level: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'active'")
    )
    external_grant_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_mock: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    access_request: Mapped[AccessRequest] = relationship(
        foreign_keys=[access_request_id]
    )
    approval_decision: Mapped[ApprovalDecision] = relationship(
        foreign_keys=[approval_decision_id]
    )
    user: Mapped[User] = relationship(foreign_keys=[user_id])


class AccessProvisioningOutbox(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Durable transactional outbox entry for asynchronous access provisioning."""

    __tablename__ = "access_provisioning_outbox"
    __table_args__ = (
        CheckConstraint(
            "char_length(btrim(idempotency_key)) >= 1",
            name="idempotency_key_non_empty",
        ),
        CheckConstraint(
            "char_length(parameter_hash) = 64",
            name="parameter_hash_sha256",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'retry_wait', "
            "'completed', 'dead_letter', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="attempt_count_non_negative",
        ),
        CheckConstraint(
            "max_attempts >= 1",
            name="max_attempts_positive",
        ),
        CheckConstraint(
            "fencing_token >= 0",
            name="fencing_token_non_negative",
        ),
        CheckConstraint(
            "lease_owner IS NULL OR char_length(btrim(lease_owner)) >= 1",
            name="lease_owner_non_empty",
        ),
        CheckConstraint(
            "last_error_code IS NULL OR "
            "(char_length(btrim(last_error_code)) >= 1 AND char_length(last_error_code) <= 128)",
            name="last_error_code_valid",
        ),
        Index(
            "ix_access_provisioning_outbox_claimable",
            "status",
            "available_at",
            postgresql_where=text("status IN ('pending', 'retry_wait')"),
        ),
        Index(
            "ix_access_provisioning_outbox_processing_lease",
            "lease_expires_at",
            postgresql_where=text("status = 'processing'"),
        ),
        Index(
            "ix_access_provisioning_outbox_completed_at",
            "completed_at",
            postgresql_where=text("status IN ('completed', 'cancelled')"),
        ),
    )

    access_request_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("access_requests.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    approval_decision_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("approval_decisions.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    idempotency_key: Mapped[str] = mapped_column(
        Text, nullable=False, unique=True
    )
    parameter_hash: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("8")
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    lease_owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    fencing_token: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    execution_deadline_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    access_request: Mapped[AccessRequest] = relationship(
        foreign_keys=[access_request_id]
    )
    approval_decision: Mapped[ApprovalDecision] = relationship(
        foreign_keys=[approval_decision_id]
    )

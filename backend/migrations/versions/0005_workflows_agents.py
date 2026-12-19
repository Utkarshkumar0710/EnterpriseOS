"""Phase 5.1: Workflow, agent, tool execution, and pending access request foundation.

Revision ID: 0005_workflows_agents
Revises: 0004_knowledge
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_workflows_agents"
down_revision: str | None = "0004_knowledge"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_WORKFLOW_TABLES = (
    "conversations",
    "messages",
    "workflow_executions",
    "tool_executions",
    "access_requests",
)


def upgrade() -> None:
    """Create workflow, conversation, tool execution, and pending access request tables."""
    op.create_table(
        "conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_conversations"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_conversations_user_id_users",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_conversations_user_updated",
        "conversations",
        ["user_id", "updated_at"],
    )
    op.create_index("ix_conversations_created_at", "conversations", ["created_at"])

    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("citations_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_messages"),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name="fk_messages_conversation_id_conversations",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "role IN ('user', 'assistant', 'system')",
            name="ck_messages_role_valid",
        ),
        sa.CheckConstraint(
            "char_length(btrim(content)) >= 1",
            name="ck_messages_content_non_empty",
        ),
    )
    op.create_index(
        "ix_messages_conversation_created",
        "messages",
        ["conversation_id", "created_at"],
    )

    op.create_table(
        "workflow_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("selected_agent", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_workflow_executions"),
        sa.UniqueConstraint(
            "actor_user_id",
            "idempotency_key",
            name="uq_workflow_executions_actor_idempotency",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name="fk_workflow_executions_conversation_id_conversations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_workflow_executions_actor_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'awaiting_approval', "
            "'completed', 'failed', 'cancelled')",
            name="ck_workflow_executions_status_valid",
        ),
        sa.CheckConstraint(
            "char_length(btrim(idempotency_key)) >= 1",
            name="ck_workflow_executions_idempotency_key_non_empty",
        ),
        sa.CheckConstraint(
            "error_code IS NULL OR char_length(error_code) <= 64",
            name="ck_workflow_executions_error_code_length",
        ),
    )
    op.create_index(
        "ix_workflow_executions_conversation_started",
        "workflow_executions",
        ["conversation_id", "started_at"],
    )
    op.create_index(
        "ix_workflow_executions_actor_status",
        "workflow_executions",
        ["actor_user_id", "status"],
    )
    op.create_index("ix_workflow_executions_status", "workflow_executions", ["status"])

    op.create_table(
        "tool_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workflow_execution_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_name", sa.Text(), nullable=False),
        sa.Column("tool_name", sa.Text(), nullable=False),
        sa.Column(
            "outcome",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_tool_executions"),
        sa.UniqueConstraint(
            "workflow_execution_id",
            "idempotency_key",
            name="uq_tool_executions_workflow_idempotency",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_execution_id"],
            ["workflow_executions.id"],
            name="fk_tool_executions_workflow_execution_id_workflow_executions",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "char_length(btrim(agent_name)) >= 1",
            name="ck_tool_executions_agent_name_non_empty",
        ),
        sa.CheckConstraint(
            "char_length(btrim(tool_name)) >= 1",
            name="ck_tool_executions_tool_name_non_empty",
        ),
        sa.CheckConstraint(
            "outcome IN ('pending', 'succeeded', 'denied', 'failed')",
            name="ck_tool_executions_outcome_valid",
        ),
        sa.CheckConstraint(
            "char_length(btrim(idempotency_key)) >= 1",
            name="ck_tool_executions_idempotency_key_non_empty",
        ),
        sa.CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name="ck_tool_executions_latency_non_negative",
        ),
    )
    op.create_index(
        "ix_tool_executions_workflow_created",
        "tool_executions",
        ["workflow_execution_id", "created_at"],
    )
    op.create_index(
        "ix_tool_executions_tool_outcome",
        "tool_executions",
        ["tool_name", "outcome"],
    )

    op.create_table(
        "access_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requester_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resource_identifier", sa.Text(), nullable=False),
        sa.Column("requested_access_level", sa.Text(), nullable=False),
        sa.Column("business_justification", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_access_requests"),
        sa.UniqueConstraint(
            "requester_user_id",
            "idempotency_key",
            name="uq_access_requests_requester_idempotency",
        ),
        sa.ForeignKeyConstraint(
            ["requester_user_id"],
            ["users.id"],
            name="fk_access_requests_requester_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "char_length(btrim(resource_identifier)) >= 1",
            name="ck_access_requests_resource_identifier_non_empty",
        ),
        sa.CheckConstraint(
            "requested_access_level IN ('read', 'write', 'admin')",
            name="ck_access_requests_requested_access_level_valid",
        ),
        sa.CheckConstraint(
            "char_length(btrim(business_justification)) >= 1",
            name="ck_access_requests_business_justification_non_empty",
        ),
        sa.CheckConstraint(
            "status IN ('pending')",
            name="ck_access_requests_status_pending_only",
        ),
        sa.CheckConstraint(
            "char_length(btrim(idempotency_key)) >= 1",
            name="ck_access_requests_idempotency_key_non_empty",
        ),
    )
    op.create_index(
        "ix_access_requests_requester_status",
        "access_requests",
        ["requester_user_id", "status"],
    )
    op.create_index("ix_access_requests_created_at", "access_requests", ["created_at"])

    for table in _WORKFLOW_TABLES:
        op.execute(f"REVOKE ALL ON TABLE {table} FROM PUBLIC;")
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO enterpriseos_runtime;"
        )


def downgrade() -> None:
    """Drop Phase 5.1 tables in reverse dependency order."""
    op.drop_index("ix_access_requests_created_at", table_name="access_requests")
    op.drop_index("ix_access_requests_requester_status", table_name="access_requests")
    op.drop_table("access_requests")

    op.drop_index("ix_tool_executions_tool_outcome", table_name="tool_executions")
    op.drop_index("ix_tool_executions_workflow_created", table_name="tool_executions")
    op.drop_table("tool_executions")

    op.drop_index("ix_workflow_executions_status", table_name="workflow_executions")
    op.drop_index("ix_workflow_executions_actor_status", table_name="workflow_executions")
    op.drop_index("ix_workflow_executions_conversation_started", table_name="workflow_executions")
    op.drop_table("workflow_executions")

    op.drop_index("ix_messages_conversation_created", table_name="messages")
    op.drop_table("messages")

    op.drop_index("ix_conversations_created_at", table_name="conversations")
    op.drop_index("ix_conversations_user_updated", table_name="conversations")
    op.drop_table("conversations")

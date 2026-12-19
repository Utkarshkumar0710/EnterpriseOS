"""Create IT Service Desk tables (support_tickets, ticket_comments, ticket_events, notifications).

Revision ID: 0003_tickets_notifications
Revises: 0002_identity_org
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_tickets_notifications"
down_revision: str | Sequence[str] | None = "0002_identity_org"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPERATIONAL_TICKET_TABLES = (
    "support_tickets",
    "ticket_comments",
    "notifications",
)


def upgrade() -> None:
    """Create support_tickets, ticket_comments, ticket_events, and notifications."""
    # 1. support_tickets
    op.create_table(
        "support_tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "ticket_number",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("requester_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assignee_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("priority", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            server_default=sa.text("'open'"),
            nullable=False,
        ),
        sa.Column(
            "source",
            sa.Text(),
            server_default=sa.text("'web'"),
            nullable=False,
        ),
        sa.Column("ai_suggestion", sa.Text(), nullable=True),
        sa.Column("workflow_execution_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(btrim(title)) BETWEEN 5 AND 200",
            name="ck_support_tickets_title_length",
        ),
        sa.CheckConstraint(
            "char_length(btrim(description)) >= 10",
            name="ck_support_tickets_description_length",
        ),
        sa.CheckConstraint(
            "category IN ('hardware', 'software', 'network', 'account_access', 'email', 'other')",
            name="ck_support_tickets_category_valid",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')",
            name="ck_support_tickets_priority_valid",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'assigned', 'in_progress', "
            "'waiting_for_employee', 'resolved', 'closed')",
            name="ck_support_tickets_status_valid",
        ),
        sa.CheckConstraint(
            "source IN ('web', 'assistant')",
            name="ck_support_tickets_source_valid",
        ),
        sa.ForeignKeyConstraint(
            ["requester_id"],
            ["users.id"],
            name="fk_support_tickets_requester_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assignee_id"],
            ["users.id"],
            name="fk_support_tickets_assignee_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_support_tickets"),
        sa.UniqueConstraint("ticket_number", name="uq_support_tickets_ticket_number"),
        sa.UniqueConstraint("idempotency_key", name="uq_support_tickets_idempotency_key"),
    )
    op.create_index(
        "ix_support_tickets_requester_status",
        "support_tickets",
        ["requester_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_support_tickets_assignee_status",
        "support_tickets",
        ["assignee_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_support_tickets_status_priority_created",
        "support_tickets",
        ["status", "priority", "created_at"],
        unique=False,
    )

    # 2. ticket_comments
    op.create_table(
        "ticket_comments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ticket_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "is_internal",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(btrim(body)) >= 1",
            name="ck_ticket_comments_body_non_empty",
        ),
        sa.ForeignKeyConstraint(
            ["ticket_id"],
            ["support_tickets.id"],
            name="fk_ticket_comments_ticket_id_support_tickets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["author_id"],
            ["users.id"],
            name="fk_ticket_comments_author_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ticket_comments"),
    )
    op.create_index(
        "ix_ticket_comments_ticket_created",
        "ticket_comments",
        ["ticket_id", "created_at"],
        unique=False,
    )

    # 3. ticket_events (immutable append-only timeline)
    op.create_table(
        "ticket_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ticket_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("from_value", sa.Text(), nullable=True),
        sa.Column("to_value", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type IN ('created', 'status_changed', 'assigned', "
            "'priority_changed', 'commented', 'ai_suggested')",
            name="ck_ticket_events_event_type_valid",
        ),
        sa.ForeignKeyConstraint(
            ["ticket_id"],
            ["support_tickets.id"],
            name="fk_ticket_events_ticket_id_support_tickets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name="fk_ticket_events_actor_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ticket_events"),
    )
    op.create_index(
        "ix_ticket_events_ticket_created",
        "ticket_events",
        ["ticket_id", "created_at"],
        unique=False,
    )

    # Defense-in-depth append-only trigger for ticket_events
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_ticket_event_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'ticket_events is append-only; UPDATE and DELETE are prohibited'
                USING ERRCODE = '42501';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_ticket_events_immutable
        BEFORE UPDATE OR DELETE ON ticket_events
        FOR EACH ROW
        EXECUTE FUNCTION prevent_ticket_event_mutation();
        """
    )

    # 4. notifications
    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("resource_type", sa.Text(), nullable=True),
        sa.Column("resource_id", sa.Text(), nullable=True),
        sa.Column(
            "is_read",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(btrim(title)) >= 1",
            name="ck_notifications_title_non_empty",
        ),
        sa.CheckConstraint(
            "char_length(btrim(body)) >= 1",
            name="ck_notifications_body_non_empty",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_notifications_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notifications"),
    )
    op.create_index(
        "ix_notifications_user_read_created",
        "notifications",
        ["user_id", "is_read", "created_at"],
        unique=False,
    )

    # 5. Least-privilege runtime grants
    for tbl in OPERATIONAL_TICKET_TABLES:
        op.execute(f"REVOKE ALL ON TABLE {tbl} FROM PUBLIC;")
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {tbl} TO enterpriseos_runtime;"
        )

    op.execute(
        "GRANT USAGE, SELECT ON SEQUENCE support_tickets_ticket_number_seq "
        "TO enterpriseos_runtime;"
    )

    op.execute("REVOKE ALL ON TABLE ticket_events FROM PUBLIC;")
    op.execute("REVOKE ALL ON TABLE ticket_events FROM enterpriseos_runtime;")
    op.execute("GRANT SELECT, INSERT ON TABLE ticket_events TO enterpriseos_runtime;")


def downgrade() -> None:
    """Revert Phase 3.1 tables and triggers without touching Phase 2 tables."""
    op.execute("DROP TRIGGER IF EXISTS trg_ticket_events_immutable ON ticket_events;")
    op.execute("DROP FUNCTION IF EXISTS prevent_ticket_event_mutation();")

    op.drop_index("ix_notifications_user_read_created", table_name="notifications")
    op.drop_table("notifications")

    op.drop_index("ix_ticket_events_ticket_created", table_name="ticket_events")
    op.drop_table("ticket_events")

    op.drop_index("ix_ticket_comments_ticket_created", table_name="ticket_comments")
    op.drop_table("ticket_comments")

    op.drop_index(
        "ix_support_tickets_status_priority_created", table_name="support_tickets"
    )
    op.drop_index("ix_support_tickets_assignee_status", table_name="support_tickets")
    op.drop_index("ix_support_tickets_requester_status", table_name="support_tickets")
    op.drop_table("support_tickets")

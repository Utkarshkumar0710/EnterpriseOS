"""Phase 5.5.1: Human-in-the-Loop approval requests, immutable decisions, and access grants.

Revision ID: 0007_access_approvals
Revises: 0006_langgraph_checkpoints
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_access_approvals"
down_revision: str | None = "0006_langgraph_checkpoints"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Extend access_requests and create approval_requests, approval_decisions, access_grants."""
    op.drop_constraint("ck_access_requests_status_pending_only", "access_requests", type_="check")
    op.create_check_constraint(
        "ck_access_requests_status_valid",
        "access_requests",
        "status IN ('pending', 'approved', 'rejected', 'expired', "
        "'execution_pending', 'executed', 'execution_failed')",
    )
    op.add_column(
        "access_requests",
        sa.Column("workflow_execution_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column("access_requests", sa.Column("parameter_hash", sa.Text(), nullable=True))
    op.add_column(
        "access_requests",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "access_requests",
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "access_requests",
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_access_requests_workflow_execution_id_workflow_executions",
        "access_requests",
        "workflow_executions",
        ["workflow_execution_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "ck_access_requests_parameter_hash_sha256",
        "access_requests",
        "parameter_hash IS NULL OR char_length(parameter_hash) = 64",
    )
    op.create_index(
        "ix_access_requests_pending_expires",
        "access_requests",
        ["expires_at"],
        postgresql_where=sa.text("status = 'pending' AND expires_at IS NOT NULL"),
    )

    op.create_table(
        "approval_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("access_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_approver_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("approver_strategy", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("parameter_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_approval_requests"),
        sa.UniqueConstraint("access_request_id", name="uq_approval_requests_access_request_id"),
        sa.ForeignKeyConstraint(
            ["access_request_id"],
            ["access_requests.id"],
            name="fk_approval_requests_access_request_id_access_requests",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_approver_id"],
            ["users.id"],
            name="fk_approval_requests_assigned_approver_id_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "approver_strategy IN ('direct_manager', 'department_head', 'admin')",
            name="ck_approval_requests_approver_strategy_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired')",
            name="ck_approval_requests_status_valid",
        ),
        sa.CheckConstraint(
            "char_length(parameter_hash) = 64",
            name="ck_approval_requests_parameter_hash_sha256",
        ),
    )
    op.create_index(
        "ix_approval_requests_approver_pending",
        "approval_requests",
        ["assigned_approver_id", "expires_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "ix_approval_requests_pending_expires",
        "approval_requests",
        ["expires_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )

    op.create_table(
        "approval_decisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("approval_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("parameter_hash", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_approval_decisions"),
        sa.UniqueConstraint(
            "approval_request_id", name="uq_approval_decisions_approval_request_id"
        ),
        sa.UniqueConstraint(
            "actor_user_id",
            "idempotency_key",
            name="uq_approval_decisions_actor_idempotency",
        ),
        sa.ForeignKeyConstraint(
            ["approval_request_id"],
            ["approval_requests.id"],
            name="fk_approval_decisions_approval_request_id_approval_requests",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_approval_decisions_actor_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "decision IN ('approved', 'rejected')",
            name="ck_approval_decisions_decision_valid",
        ),
        sa.CheckConstraint(
            "char_length(btrim(reason)) >= 3",
            name="ck_approval_decisions_reason_non_empty",
        ),
        sa.CheckConstraint(
            "char_length(parameter_hash) = 64",
            name="ck_approval_decisions_parameter_hash_sha256",
        ),
        sa.CheckConstraint(
            "char_length(btrim(idempotency_key)) >= 1",
            name="ck_approval_decisions_idempotency_key_non_empty",
        ),
    )
    op.create_index(
        "ix_approval_decisions_actor_created",
        "approval_decisions",
        ["actor_user_id", "created_at"],
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_approval_decision_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'approval_decisions is append-only; UPDATE and DELETE are prohibited'
                USING ERRCODE = '42501';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_approval_decisions_no_mutation
        BEFORE UPDATE OR DELETE ON approval_decisions
        FOR EACH ROW
        EXECUTE FUNCTION prevent_approval_decision_mutation();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION verify_approval_decision_not_self()
        RETURNS TRIGGER AS $$
        DECLARE
            req_user_id uuid;
            is_svc boolean;
        BEGIN
            SELECT ar.requester_user_id
              INTO req_user_id
              FROM approval_requests apr
              JOIN access_requests ar ON ar.id = apr.access_request_id
             WHERE apr.id = NEW.approval_request_id;

            IF req_user_id IS NOT NULL AND req_user_id = NEW.actor_user_id THEN
                RAISE EXCEPTION 'Self-approval is prohibited'
                    USING ERRCODE = '42501';
            END IF;

            SELECT u.is_service_account
              INTO is_svc
              FROM users u
             WHERE u.id = NEW.actor_user_id;

            IF COALESCE(is_svc, false) THEN
                RAISE EXCEPTION 'Service accounts cannot record approval decisions'
                    USING ERRCODE = '42501';
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_approval_decisions_no_self
        BEFORE INSERT ON approval_decisions
        FOR EACH ROW
        EXECUTE FUNCTION verify_approval_decision_not_self();
        """
    )

    op.create_table(
        "access_grants",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("access_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("approval_decision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resource_identifier", sa.Text(), nullable=False),
        sa.Column("access_level", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
        sa.Column("external_grant_id", sa.Text(), nullable=True),
        sa.Column(
            "is_mock",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "granted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_access_grants"),
        sa.UniqueConstraint("access_request_id", name="uq_access_grants_access_request_id"),
        sa.UniqueConstraint(
            "approval_decision_id", name="uq_access_grants_approval_decision_id"
        ),
        sa.ForeignKeyConstraint(
            ["access_request_id"],
            ["access_requests.id"],
            name="fk_access_grants_access_request_id_access_requests",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["approval_decision_id"],
            ["approval_decisions.id"],
            name="fk_access_grants_approval_decision_id_approval_decisions",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_access_grants_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["revoked_by"],
            ["users.id"],
            name="fk_access_grants_revoked_by_users",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "access_level IN ('read', 'write', 'admin')",
            name="ck_access_grants_access_level_valid",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'revoked', 'expired')",
            name="ck_access_grants_status_valid",
        ),
    )
    op.create_index("ix_access_grants_user_status", "access_grants", ["user_id", "status"])

    for tbl in ("approval_requests", "access_grants"):
        op.execute(f"REVOKE ALL ON TABLE {tbl} FROM PUBLIC;")
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {tbl} TO enterpriseos_runtime;"
        )

    op.execute("REVOKE ALL ON TABLE approval_decisions FROM PUBLIC;")
    op.execute("GRANT SELECT, INSERT ON TABLE approval_decisions TO enterpriseos_runtime;")


def downgrade() -> None:
    """Drop Phase 5.5.1 tables, triggers, and restore pending-only access_requests."""
    op.drop_index("ix_access_grants_user_status", table_name="access_grants")
    op.drop_table("access_grants")

    op.execute("DROP TRIGGER IF EXISTS trg_approval_decisions_no_self ON approval_decisions;")
    op.execute("DROP FUNCTION IF EXISTS verify_approval_decision_not_self();")
    op.execute("DROP TRIGGER IF EXISTS trg_approval_decisions_no_mutation ON approval_decisions;")
    op.execute("DROP FUNCTION IF EXISTS prevent_approval_decision_mutation();")
    op.drop_index("ix_approval_decisions_actor_created", table_name="approval_decisions")
    op.drop_table("approval_decisions")

    op.drop_index("ix_approval_requests_pending_expires", table_name="approval_requests")
    op.drop_index("ix_approval_requests_approver_pending", table_name="approval_requests")
    op.drop_table("approval_requests")

    op.drop_index("ix_access_requests_pending_expires", table_name="access_requests")
    op.drop_constraint("ck_access_requests_parameter_hash_sha256", "access_requests", type_="check")
    op.drop_constraint(
        "fk_access_requests_workflow_execution_id_workflow_executions",
        "access_requests",
        type_="foreignkey",
    )
    op.drop_column("access_requests", "executed_at")
    op.drop_column("access_requests", "decided_at")
    op.drop_column("access_requests", "expires_at")
    op.drop_column("access_requests", "parameter_hash")
    op.drop_column("access_requests", "workflow_execution_id")

    op.drop_constraint("ck_access_requests_status_valid", "access_requests", type_="check")
    op.create_check_constraint(
        "ck_access_requests_status_pending_only",
        "access_requests",
        "status IN ('pending')",
    )

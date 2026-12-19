"""Phase 7.1.2.1: Transactional outbox table for durable access provisioning.

Revision ID: 0008_access_provisioning_outbox
Revises: 0007_access_approvals
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_access_provisioning_outbox"
down_revision: str | None = "0007_access_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create access_provisioning_outbox table, constraints, indexes, and runtime DML grants."""
    op.create_table(
        "access_provisioning_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("access_request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("approval_decision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("parameter_hash", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default=sa.text("8")),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("lease_owner", sa.Text(), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fencing_token", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("execution_deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error_code", sa.Text(), nullable=True),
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
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_access_provisioning_outbox"),
        sa.UniqueConstraint(
            "access_request_id",
            name="uq_access_provisioning_outbox_access_request_id",
        ),
        sa.UniqueConstraint(
            "approval_decision_id",
            name="uq_access_provisioning_outbox_approval_decision_id",
        ),
        sa.UniqueConstraint(
            "idempotency_key",
            name="uq_access_provisioning_outbox_idempotency_key",
        ),
        sa.ForeignKeyConstraint(
            ["access_request_id"],
            ["access_requests.id"],
            name="fk_outbox_access_request_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["approval_decision_id"],
            ["approval_decisions.id"],
            name="fk_outbox_approval_decision_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "char_length(btrim(idempotency_key)) >= 1",
            name="ck_access_provisioning_outbox_idempotency_key_non_empty",
        ),
        sa.CheckConstraint(
            "char_length(parameter_hash) = 64",
            name="ck_access_provisioning_outbox_parameter_hash_sha256",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'retry_wait', "
            "'completed', 'dead_letter', 'cancelled')",
            name="ck_access_provisioning_outbox_status_valid",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="ck_access_provisioning_outbox_attempt_count_non_negative",
        ),
        sa.CheckConstraint(
            "max_attempts >= 1",
            name="ck_access_provisioning_outbox_max_attempts_positive",
        ),
        sa.CheckConstraint(
            "fencing_token >= 0",
            name="ck_access_provisioning_outbox_fencing_token_non_negative",
        ),
        sa.CheckConstraint(
            "lease_owner IS NULL OR char_length(btrim(lease_owner)) >= 1",
            name="ck_access_provisioning_outbox_lease_owner_non_empty",
        ),
        sa.CheckConstraint(
            "last_error_code IS NULL OR "
            "(char_length(btrim(last_error_code)) >= 1 AND char_length(last_error_code) <= 128)",
            name="ck_access_provisioning_outbox_last_error_code_valid",
        ),
    )

    op.create_index(
        "ix_access_provisioning_outbox_claimable",
        "access_provisioning_outbox",
        ["status", "available_at"],
        postgresql_where=sa.text("status IN ('pending', 'retry_wait')"),
    )
    op.create_index(
        "ix_access_provisioning_outbox_processing_lease",
        "access_provisioning_outbox",
        ["lease_expires_at"],
        postgresql_where=sa.text("status = 'processing'"),
    )
    op.create_index(
        "ix_access_provisioning_outbox_completed_at",
        "access_provisioning_outbox",
        ["completed_at"],
        postgresql_where=sa.text("status IN ('completed', 'cancelled')"),
    )

    op.execute("REVOKE ALL ON TABLE access_provisioning_outbox FROM PUBLIC, enterpriseos_runtime;")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON TABLE access_provisioning_outbox TO enterpriseos_runtime;"
    )


def downgrade() -> None:
    """Drop access_provisioning_outbox table and indexes safely."""
    op.drop_index(
        "ix_access_provisioning_outbox_completed_at",
        table_name="access_provisioning_outbox",
    )
    op.drop_index(
        "ix_access_provisioning_outbox_processing_lease",
        table_name="access_provisioning_outbox",
    )
    op.drop_index(
        "ix_access_provisioning_outbox_claimable",
        table_name="access_provisioning_outbox",
    )
    op.drop_table("access_provisioning_outbox")

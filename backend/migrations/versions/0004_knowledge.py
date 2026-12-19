"""Phase 4.1: Knowledge Base & RAG database foundation.

Revision ID: 0004_knowledge
Revises: 0003_tickets_notifications
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0004_knowledge"
down_revision: str | None = "0003_tickets_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KNOWLEDGE_TABLES = (
    "documents",
    "document_permissions",
    "document_chunks",
    "company_policies",
)


def upgrade() -> None:
    """Create Knowledge Base & RAG tables, indexes, constraints, and runtime grants."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("access_level", sa.Text(), nullable=False),
        sa.Column("department_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("version_group_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("previous_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "is_latest",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=True),
        sa.Column("embedding_model", sa.Text(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
        sa.UniqueConstraint("storage_path", name="uq_documents_storage_path"),
        sa.UniqueConstraint(
            "version_group_id",
            "version",
            name="uq_documents_version_group_version",
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["departments.id"],
            name="fk_documents_department_id_departments",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"],
            ["users.id"],
            name="fk_documents_uploaded_by_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["previous_version_id"],
            ["documents.id"],
            name="fk_documents_previous_version_id_documents",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "char_length(btrim(title)) >= 1",
            name="ck_documents_title_non_empty",
        ),
        sa.CheckConstraint(
            "mime_type IN ('application/pdf', 'text/plain')",
            name="ck_documents_mime_type_valid",
        ),
        sa.CheckConstraint("size_bytes > 0", name="ck_documents_size_bytes_positive"),
        sa.CheckConstraint(
            "access_level IN ('public', 'department', 'role', 'restricted')",
            name="ck_documents_access_level_valid",
        ),
        sa.CheckConstraint(
            "access_level <> 'department' OR department_id IS NOT NULL",
            name="ck_documents_department_required",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'ready', 'failed', 'archived')",
            name="ck_documents_status_valid",
        ),
        sa.CheckConstraint("version >= 1", name="ck_documents_version_positive"),
    )
    op.create_index(
        "uq_documents_version_group_latest",
        "documents",
        ["version_group_id"],
        unique=True,
        postgresql_where=sa.text("is_latest IS TRUE"),
    )
    op.create_index(
        "uq_documents_active_sha256",
        "documents",
        ["sha256"],
        unique=True,
        postgresql_where=sa.text("status <> 'archived'"),
    )
    op.create_index("ix_documents_status", "documents", ["status"])
    op.create_index(
        "ix_documents_access_department",
        "documents",
        ["access_level", "department_id"],
    )
    op.create_index("ix_documents_version_group", "documents", ["version_group_id"])

    op.create_table(
        "document_permissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("principal_type", sa.Text(), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("department_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_permissions"),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_permissions_document_id_documents",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_document_permissions_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name="fk_document_permissions_role_id_roles",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["departments.id"],
            name="fk_document_permissions_department_id_departments",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "principal_type IN ('user', 'role', 'department')",
            name="ck_document_permissions_principal_type_valid",
        ),
        sa.CheckConstraint(
            "(principal_type = 'user' AND user_id IS NOT NULL "
            "AND role_id IS NULL AND department_id IS NULL) "
            "OR (principal_type = 'role' AND role_id IS NOT NULL "
            "AND user_id IS NULL AND department_id IS NULL) "
            "OR (principal_type = 'department' AND department_id IS NOT NULL "
            "AND user_id IS NULL AND role_id IS NULL)",
            name="ck_document_permissions_single_principal_match",
        ),
    )
    op.create_index(
        "uq_document_permissions_user",
        "document_permissions",
        ["document_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("user_id IS NOT NULL"),
    )
    op.create_index(
        "uq_document_permissions_role",
        "document_permissions",
        ["document_id", "role_id"],
        unique=True,
        postgresql_where=sa.text("role_id IS NOT NULL"),
    )
    op.create_index(
        "uq_document_permissions_department",
        "document_permissions",
        ["document_id", "department_id"],
        unique=True,
        postgresql_where=sa.text("department_id IS NOT NULL"),
    )

    op.create_table(
        "document_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column(
            "content_tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', content)", persisted=True),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_chunks"),
        sa.UniqueConstraint(
            "document_id",
            "chunk_index",
            name="uq_document_chunks_doc_chunk",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_chunks_document_id_documents",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "chunk_index >= 0",
            name="ck_document_chunks_chunk_index_non_negative",
        ),
        sa.CheckConstraint(
            "char_length(btrim(content)) >= 1",
            name="ck_document_chunks_content_non_empty",
        ),
        sa.CheckConstraint(
            "token_count > 0",
            name="ck_document_chunks_token_count_positive",
        ),
    )
    op.create_index(
        "ix_document_chunks_document_id",
        "document_chunks",
        ["document_id"],
    )
    op.create_index(
        "ix_document_chunks_embedding_hnsw",
        "document_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        "ix_document_chunks_content_tsv",
        "document_chunks",
        ["content_tsv"],
        postgresql_using="gin",
    )

    op.create_table(
        "company_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_company_policies"),
        sa.UniqueConstraint("code", name="uq_company_policies_code"),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_company_policies_document_id_documents",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_company_policies_owner_id_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name="fk_company_policies_updated_by_users",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "char_length(btrim(title)) >= 1",
            name="ck_company_policies_title_non_empty",
        ),
        sa.CheckConstraint(
            "category IN ('access', 'it', 'hr', 'security', 'finance', 'general')",
            name="ck_company_policies_category_valid",
        ),
        sa.CheckConstraint(
            "char_length(btrim(body)) >= 1",
            name="ck_company_policies_body_non_empty",
        ),
        sa.CheckConstraint("version >= 1", name="ck_company_policies_version_positive"),
    )

    for table in _KNOWLEDGE_TABLES:
        op.execute(f"REVOKE ALL ON TABLE {table} FROM PUBLIC;")
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO enterpriseos_runtime;"
        )


def downgrade() -> None:
    """Drop Knowledge Base & RAG tables in reverse dependency order."""
    op.drop_table("company_policies")

    op.drop_index("ix_document_chunks_content_tsv", table_name="document_chunks")
    op.drop_index("ix_document_chunks_embedding_hnsw", table_name="document_chunks")
    op.drop_index("ix_document_chunks_document_id", table_name="document_chunks")
    op.drop_table("document_chunks")

    op.drop_index("uq_document_permissions_department", table_name="document_permissions")
    op.drop_index("uq_document_permissions_role", table_name="document_permissions")
    op.drop_index("uq_document_permissions_user", table_name="document_permissions")
    op.drop_table("document_permissions")

    op.drop_index("ix_documents_version_group", table_name="documents")
    op.drop_index("ix_documents_access_department", table_name="documents")
    op.drop_index("ix_documents_status", table_name="documents")
    op.drop_index("uq_documents_active_sha256", table_name="documents")
    op.drop_index("uq_documents_version_group_latest", table_name="documents")
    op.drop_table("documents")

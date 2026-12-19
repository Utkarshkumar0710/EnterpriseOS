"""Knowledge Base & RAG ORM models: documents, permissions, chunks, and policies."""

import uuid
from datetime import date, datetime

from pgvector.sqlalchemy import Vector  # type: ignore[import-untyped]
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.identity import Department, Role, User


class Document(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Versioned Knowledge Base document with access level and ingestion status."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("char_length(btrim(title)) >= 1", name="title_non_empty"),
        CheckConstraint(
            "mime_type IN ('application/pdf', 'text/plain')",
            name="mime_type_valid",
        ),
        CheckConstraint("size_bytes > 0", name="size_bytes_positive"),
        CheckConstraint(
            "access_level IN ('public', 'department', 'role', 'restricted')",
            name="access_level_valid",
        ),
        CheckConstraint(
            "access_level <> 'department' OR department_id IS NOT NULL",
            name="department_required",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'ready', 'failed', 'archived')",
            name="status_valid",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
        UniqueConstraint(
            "version_group_id",
            "version",
            name="uq_documents_version_group_version",
        ),
        Index(
            "uq_documents_version_group_latest",
            "version_group_id",
            unique=True,
            postgresql_where=text("is_latest IS TRUE"),
        ),
        Index(
            "uq_documents_active_sha256",
            "sha256",
            unique=True,
            postgresql_where=text("status <> 'archived'"),
        ),
        Index("ix_documents_status", "status"),
        Index("ix_documents_access_department", "access_level", "department_id"),
        Index("ix_documents_version_group", "version_group_id"),
    )

    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    access_level: Mapped[str] = mapped_column(Text, nullable=False)
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=True,
    )
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    version_group_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False
    )
    previous_version_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_latest: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    department: Mapped[Department | None] = relationship(foreign_keys=[department_id])
    uploader: Mapped[User] = relationship(foreign_keys=[uploaded_by])
    previous_version: Mapped["Document | None"] = relationship(
        remote_side="Document.id",
        foreign_keys=[previous_version_id],
    )
    permissions: Mapped[list["DocumentPermission"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
    )
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
    )


class DocumentPermission(UUIDPrimaryKeyMixin, Base):
    """Explicit principal permission grant for role or restricted documents."""

    __tablename__ = "document_permissions"
    __table_args__ = (
        CheckConstraint(
            "principal_type IN ('user', 'role', 'department')",
            name="principal_type_valid",
        ),
        CheckConstraint(
            "(principal_type = 'user' AND user_id IS NOT NULL "
            "AND role_id IS NULL AND department_id IS NULL) "
            "OR (principal_type = 'role' AND role_id IS NOT NULL "
            "AND user_id IS NULL AND department_id IS NULL) "
            "OR (principal_type = 'department' AND department_id IS NOT NULL "
            "AND user_id IS NULL AND role_id IS NULL)",
            name="single_principal_match",
        ),
        Index(
            "uq_document_permissions_user",
            "document_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
        Index(
            "uq_document_permissions_role",
            "document_id",
            "role_id",
            unique=True,
            postgresql_where=text("role_id IS NOT NULL"),
        ),
        Index(
            "uq_document_permissions_department",
            "document_id",
            "department_id",
            unique=True,
            postgresql_where=text("department_id IS NOT NULL"),
        ),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    principal_type: Mapped[str] = mapped_column(Text, nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    role_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("roles.id", ondelete="CASCADE"),
        nullable=True,
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("departments.id", ondelete="CASCADE"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    document: Mapped[Document] = relationship(back_populates="permissions")
    user: Mapped[User | None] = relationship(foreign_keys=[user_id])
    role: Mapped[Role | None] = relationship(foreign_keys=[role_id])
    department: Mapped[Department | None] = relationship(foreign_keys=[department_id])


class DocumentChunk(UUIDPrimaryKeyMixin, Base):
    """Chunked document text with 384-dim pgvector embedding and optional FTS."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        CheckConstraint("chunk_index >= 0", name="chunk_index_non_negative"),
        CheckConstraint("char_length(btrim(content)) >= 1", name="content_non_empty"),
        CheckConstraint("token_count > 0", name="token_count_positive"),
        UniqueConstraint(
            "document_id",
            "chunk_index",
            name="uq_document_chunks_doc_chunk",
        ),
        Index("ix_document_chunks_document_id", "document_id"),
        Index(
            "ix_document_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index(
            "ix_document_chunks_content_tsv",
            "content_tsv",
            postgresql_using="gin",
        ),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(384), nullable=False)
    content_tsv: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', content)", persisted=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    document: Mapped[Document] = relationship(back_populates="chunks")


class CompanyPolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Human-readable enterprise policy optionally published into Knowledge Base."""

    __tablename__ = "company_policies"
    __table_args__ = (
        CheckConstraint("char_length(btrim(title)) >= 1", name="title_non_empty"),
        CheckConstraint(
            "category IN ('access', 'it', 'hr', 'security', 'finance', 'general')",
            name="category_valid",
        ),
        CheckConstraint("char_length(btrim(body)) >= 1", name="body_non_empty"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    document: Mapped[Document | None] = relationship(foreign_keys=[document_id])
    owner: Mapped[User | None] = relationship(foreign_keys=[owner_id])
    updater: Mapped[User | None] = relationship(foreign_keys=[updated_by])

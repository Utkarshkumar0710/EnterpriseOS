"""Pydantic v2 schemas for Knowledge Base documents, retrieval, RAG, and policies."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DocumentAccessLevel(StrEnum):
    """Access control classification for Knowledge Base documents."""

    PUBLIC = "public"
    DEPARTMENT = "department"
    ROLE = "role"
    RESTRICTED = "restricted"


class DocumentStatus(StrEnum):
    """Lifecycle and ingestion status of a Knowledge Base document."""

    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"
    ARCHIVED = "archived"


class DocumentMimeType(StrEnum):
    """Supported document MIME types."""

    PDF = "application/pdf"
    TEXT = "text/plain"


class PrincipalType(StrEnum):
    """Supported explicit document permission principal types."""

    USER = "user"
    ROLE = "role"
    DEPARTMENT = "department"


class PolicyCategory(StrEnum):
    """Allowed enterprise policy categories."""

    ACCESS = "access"
    IT = "it"
    HR = "hr"
    SECURITY = "security"
    FINANCE = "finance"
    GENERAL = "general"


class DocumentPermissionGrant(BaseModel):
    """Explicit principal grant attached to a role or restricted document."""

    model_config = ConfigDict(extra="forbid")

    principal_type: PrincipalType
    principal_id: uuid.UUID


class DocumentPermissionResponse(BaseModel):
    """Serialized DocumentPermission grant."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    principal_type: PrincipalType
    user_id: uuid.UUID | None = None
    role_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    created_at: datetime


class DocumentUploadRequest(BaseModel):
    """Validated metadata for uploading a new document or new document version."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: DocumentMimeType
    access_level: DocumentAccessLevel
    department_id: uuid.UUID | None = None
    permissions: list[DocumentPermissionGrant] = Field(default_factory=list)
    version_group_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def validate_access_constraints(self) -> DocumentUploadRequest:
        """Enforce department_id for department docs and grants for role/restricted docs."""
        self.title = self.title.strip()
        if not self.title:
            raise ValueError("title must not be blank.")
        if self.access_level == DocumentAccessLevel.DEPARTMENT and self.department_id is None:
            raise ValueError("department_id is required when access_level is 'department'.")
        if (
            self.access_level in {DocumentAccessLevel.ROLE, DocumentAccessLevel.RESTRICTED}
            and not self.permissions
        ):
            raise ValueError(
                "At least one explicit permission grant is required for "
                "'role' or 'restricted' documents."
            )
        return self


class DocumentPermissionsUpdateRequest(BaseModel):
    """Replace explicit permission grants on an existing document."""

    model_config = ConfigDict(extra="forbid")

    access_level: DocumentAccessLevel | None = None
    department_id: uuid.UUID | None = None
    permissions: list[DocumentPermissionGrant] = Field(default_factory=list)


class DocumentPermissionsReadResponse(BaseModel):
    """Admin-only metadata response for pre-populating document permissions."""

    document_id: uuid.UUID
    access_level: DocumentAccessLevel
    department_id: uuid.UUID | None = None
    permissions: list[DocumentPermissionResponse] = Field(default_factory=list)


class DocumentSummaryResponse(BaseModel):
    """Knowledge Base document metadata summary."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str | None = None
    file_name: str
    mime_type: str
    size_bytes: int
    sha256: str
    access_level: DocumentAccessLevel
    department_id: uuid.UUID | None = None
    uploaded_by: uuid.UUID
    status: DocumentStatus
    version: int
    version_group_id: uuid.UUID
    previous_version_id: uuid.UUID | None = None
    is_latest: bool
    page_count: int | None = None
    chunk_count: int | None = None
    embedding_model: str | None = None
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DocumentDetailResponse(DocumentSummaryResponse):
    """Document metadata including explicit permission grants."""

    permissions: list[DocumentPermissionResponse] = Field(default_factory=list)


class DocumentListResponse(BaseModel):
    """Paginated list of documents."""

    items: list[DocumentSummaryResponse]
    total: int
    limit: int
    offset: int


class RetrievalQueryRequest(BaseModel):
    """Request parameters for permission-filtered vector retrieval."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    department_id: uuid.UUID | None = None
    access_level: DocumentAccessLevel | None = None
    document_id: uuid.UUID | None = None


class RetrievedChunkResponse(BaseModel):
    """Authorized retrieved chunk with similarity score and document metadata."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    version: int
    page_number: int | None = None
    chunk_index: int
    content: str
    score: float
    rrf_score: float | None = None


class RetrievalResponse(BaseModel):
    """Result of permission-filtered retrieval."""

    query: str
    hits: list[RetrievedChunkResponse]
    latency_ms: float


class RAGQueryRequest(BaseModel):
    """Internal/service request payload for grounded RAG question answering."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    department_id: uuid.UUID | None = None
    access_level: DocumentAccessLevel | None = None
    min_similarity_score: float | None = Field(default=None, ge=0.0, le=1.0)


class KnowledgeQueryRequest(BaseModel):
    """Public API request payload for grounded RAG question answering."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=3, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=10)
    department_id: uuid.UUID | None = None
    access_level: DocumentAccessLevel | None = None

    @model_validator(mode="after")
    def validate_trimmed_query(self) -> KnowledgeQueryRequest:
        """Ensure query has at least 3 non-whitespace characters."""
        self.query = self.query.strip()
        if len(self.query) < 3:
            raise ValueError("query must contain at least 3 non-whitespace characters.")
        return self


class RAGCitationResponse(BaseModel):
    """Validated citation pointing strictly to an authorized retrieved chunk."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    version: int
    page_number: int | None = None
    score: float
    snippet: str


class RAGQueryResponse(BaseModel):
    """Grounded RAG answer with validated citations and fallback status."""

    query: str
    answer: str
    citations: list[RAGCitationResponse]
    confidence: float
    is_fallback: bool
    latency_ms: float


class PolicyCreateRequest(BaseModel):
    """Create a new enterprise CompanyPolicy."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=1, max_length=255)
    category: PolicyCategory
    body: str = Field(min_length=1, max_length=50000)
    effective_from: date | None = None
    document_id: uuid.UUID | None = None


class PolicyUpdateRequest(BaseModel):
    """Update an existing CompanyPolicy (increments version when body/title changes)."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=255)
    category: PolicyCategory | None = None
    body: str | None = Field(default=None, min_length=1, max_length=50000)
    is_active: bool | None = None
    effective_from: date | None = None
    document_id: uuid.UUID | None = None


class PolicyResponse(BaseModel):
    """Serialized CompanyPolicy response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    title: str
    category: PolicyCategory
    body: str
    version: int
    is_active: bool
    effective_from: date | None = None
    document_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None
    updated_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class PolicyListResponse(BaseModel):
    """Paginated list of CompanyPolicy records."""

    items: list[PolicyResponse]
    total: int
    limit: int
    offset: int

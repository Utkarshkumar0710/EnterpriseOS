"""Knowledge Base document ingestion, versioning, archival, and permission service."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from pathlib import Path

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.ids import uuid7
from app.models.identity import Department, Role, User
from app.models.knowledge import Document, DocumentChunk, DocumentPermission
from app.rag.embeddings import (
    EmbeddingProvider,
    EmbeddingUnavailableError,
    get_embedding_provider,
)
from app.rag.processor import (
    DocumentProcessor,
    DocumentValidationError,
    ExtractedPage,
    TextChunk,
)
from app.repositories.knowledge_repository import DocumentRepository, KnowledgeChunkRepository
from app.schemas.knowledge import (
    DocumentAccessLevel,
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentPermissionGrant,
    DocumentPermissionResponse,
    DocumentPermissionsReadResponse,
    DocumentPermissionsUpdateRequest,
    DocumentSummaryResponse,
    DocumentUploadRequest,
    PrincipalType,
)
from app.security.context import ActorContext
from app.services.audit_service import AuditService
from app.services.exceptions import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from app.services.knowledge_authz import KnowledgeAuthorizationService

logger = structlog.get_logger(__name__)


class DocumentService:
    """Manages Knowledge Base document lifecycle, ingestion, versioning, and permissions."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        processor: DocumentProcessor | None = None,
        embedder: EmbeddingProvider | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._repo = DocumentRepository(session)
        self._chunk_repo = KnowledgeChunkRepository(session)
        self._authz = KnowledgeAuthorizationService(session)
        self._audit = AuditService(session)
        self._processor = processor or DocumentProcessor(
            max_upload_bytes=self._settings.knowledge_max_upload_bytes,
            target_tokens=self._settings.rag_chunk_target_tokens,
            overlap_tokens=self._settings.rag_chunk_overlap_tokens,
        )
        self._embedder = embedder or get_embedding_provider(self._settings)

    async def _validate_grant_targets(
        self,
        grants: list[DocumentPermissionGrant],
    ) -> None:
        """Verify referenced user/role/department principals exist."""
        for grant in grants:
            if grant.principal_type == PrincipalType.USER:
                exists_id = (
                    await self._session.execute(
                        select(User.id).where(User.id == grant.principal_id).limit(1)
                    )
                ).scalar_one_or_none()
            elif grant.principal_type == PrincipalType.ROLE:
                exists_id = (
                    await self._session.execute(
                        select(Role.id).where(Role.id == grant.principal_id).limit(1)
                    )
                ).scalar_one_or_none()
            else:
                exists_id = (
                    await self._session.execute(
                        select(Department.id)
                        .where(Department.id == grant.principal_id)
                        .limit(1)
                    )
                ).scalar_one_or_none()
            if exists_id is None:
                raise NotFoundError(
                    f"Permission target {grant.principal_type} '{grant.principal_id}' not found."
                )

    def _build_permission_rows(
        self,
        document_id: uuid.UUID,
        grants: list[DocumentPermissionGrant],
    ) -> list[DocumentPermission]:
        rows: list[DocumentPermission] = []
        seen: set[tuple[PrincipalType, uuid.UUID]] = set()
        for grant in grants:
            key = (grant.principal_type, grant.principal_id)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                DocumentPermission(
                    id=uuid7(),
                    document_id=document_id,
                    principal_type=grant.principal_type.value,
                    user_id=grant.principal_id
                    if grant.principal_type == PrincipalType.USER
                    else None,
                    role_id=grant.principal_id
                    if grant.principal_type == PrincipalType.ROLE
                    else None,
                    department_id=grant.principal_id
                    if grant.principal_type == PrincipalType.DEPARTMENT
                    else None,
                )
            )
        return rows

    def _cleanup_new_file(self, target_path: Path | None) -> None:
        """Safely delete a newly written file on ingestion failure."""
        if target_path is None:
            return
        try:
            target_path.unlink(missing_ok=True)
        except OSError as exc:
            logger.error(
                "kb_storage_cleanup_failed",
                storage_path=str(target_path),
                error=str(exc),
            )

    def _extract_chunk_and_embed(
        self,
        *,
        content: bytes,
        mime_type: str,
    ) -> tuple[list[ExtractedPage], list[TextChunk], list[list[float]]]:
        """Run synchronous CPU-bound PDF/TXT extraction, chunking, and embedding."""
        pages = self._processor.extract_pages(content=content, mime_type=mime_type)
        chunks = self._processor.chunk_pages(pages)
        embeddings = self._embedder.embed_texts([chunk.content for chunk in chunks])
        return pages, chunks, embeddings

    def _write_file_bytes(self, target_path: Path, content: bytes) -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(content)

    def _map_upload_integrity_error(self, exc: IntegrityError) -> ConflictError | None:
        """Map known unique constraint violations on upload to safe ConflictErrors."""
        orig = exc.orig
        sqlstate = getattr(orig, "sqlstate", None)
        constraint = getattr(orig, "constraint_name", None) or ""
        msg = str(orig) if orig is not None else str(exc)

        if sqlstate == "23505" or "unique" in msg.lower():
            if "uq_documents_active_sha256" in constraint or "uq_documents_active_sha256" in msg:
                return ConflictError(
                    "An active Knowledge Base document with identical SHA-256 content "
                    "already exists."
                )
            if (
                "uq_documents_version_group_latest" in constraint
                or "uq_documents_version_group_version" in constraint
                or "uq_documents_version_group_latest" in msg
                or "uq_documents_version_group_version" in msg
            ):
                return ConflictError(
                    "Concurrent document version update detected; please retry."
                )
        return None

    async def upload_and_ingest(
        self,
        actor: ActorContext,
        request: DocumentUploadRequest,
        content: bytes,
    ) -> DocumentDetailResponse:
        """Validate, store, extract, chunk, embed, and persist a Knowledge Base document."""
        await self._authz.require_active_admin(actor)

        try:
            validated = self._processor.validate_upload(
                file_name=request.file_name,
                mime_type=request.mime_type.value,
                content=content,
            )
        except DocumentValidationError as exc:
            raise ValidationError(str(exc)) from exc

        existing = await self._repo.get_by_active_sha256(validated.sha256)
        if existing is not None:
            raise ConflictError(
                "An active Knowledge Base document with identical SHA-256 content already exists."
            )

        if request.department_id is not None:
            dept = (
                await self._session.execute(
                    select(Department.id).where(Department.id == request.department_id).limit(1)
                )
            ).scalar_one_or_none()
            if dept is None:
                raise NotFoundError("Target department not found.")

        await self._validate_grant_targets(request.permissions)

        # Extract, chunk, and embed off the event loop BEFORE touching filesystem or DB state
        try:
            pages, chunks, embeddings = await asyncio.to_thread(
                self._extract_chunk_and_embed,
                content=content,
                mime_type=validated.mime_type,
            )
        except DocumentValidationError as exc:
            raise ValidationError(str(exc)) from exc
        except EmbeddingUnavailableError as exc:
            raise ServiceUnavailableError(str(exc)) from exc
        if len(embeddings) != len(chunks):
            raise ValidationError("Embedding provider returned mismatched vector count.")

        version = 1
        previous_version_id: uuid.UUID | None = None
        version_group_id = request.version_group_id or uuid7()
        if request.version_group_id is not None:
            latest = await self._repo.get_latest_in_group(request.version_group_id)
            if latest is None:
                raise NotFoundError("Target document version_group_id was not found.")
            version = latest.version + 1
            previous_version_id = latest.id

        rel_path, target_path = self._processor.build_safe_storage_path(
            storage_root=self._settings.knowledge_storage_dir,
            version_group_id=version_group_id,
            mime_type=validated.mime_type,
        )

        written_path: Path | None = None
        try:
            await asyncio.to_thread(self._write_file_bytes, target_path, content)
            written_path = target_path

            if request.version_group_id is not None:
                await self._repo.clear_latest_in_group(version_group_id)

            doc_id = uuid7()
            document = Document(
                id=doc_id,
                title=request.title,
                description=request.description,
                file_name=validated.file_name,
                storage_path=rel_path,
                mime_type=validated.mime_type,
                size_bytes=validated.size_bytes,
                sha256=validated.sha256,
                access_level=request.access_level.value,
                department_id=request.department_id,
                uploaded_by=actor.user_id,
                status="processing",
                version=version,
                version_group_id=version_group_id,
                previous_version_id=previous_version_id,
                is_latest=True,
            )
            await self._repo.create_document(document)

            perm_rows = self._build_permission_rows(doc_id, request.permissions)
            if perm_rows:
                await self._repo.replace_permissions(doc_id, perm_rows)

            chunk_rows = [
                DocumentChunk(
                    id=uuid7(),
                    document_id=doc_id,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    page_number=chunk.page_number,
                    token_count=chunk.token_count,
                    embedding=embedding,
                )
                for chunk, embedding in zip(chunks, embeddings, strict=True)
            ]
            await self._chunk_repo.bulk_create(chunk_rows)

            document.status = "ready"
            document.page_count = len(pages)
            document.chunk_count = len(chunk_rows)
            document.embedding_model = self._embedder.model_name

            await self._audit.log_event(
                actor_user_id=actor.user_id,
                action="kb.document.uploaded",
                category="admin",
                outcome="success",
                resource_type="document",
                resource_id=str(doc_id),
                details={
                    "access_level": document.access_level,
                    "version": document.version,
                    "version_group_id": str(document.version_group_id),
                    "chunk_count": document.chunk_count,
                    "sha256": document.sha256,
                },
            )
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            self._cleanup_new_file(written_path)
            mapped = self._map_upload_integrity_error(exc)
            if mapped is not None:
                raise mapped from exc
            raise
        except Exception:
            await self._session.rollback()
            self._cleanup_new_file(written_path)
            raise

        reloaded = await self._repo.get_by_id_with_permissions(doc_id)
        assert reloaded is not None  # noqa: S101
        return DocumentDetailResponse.model_validate(reloaded)

    async def update_permissions(
        self,
        actor: ActorContext,
        document_id: uuid.UUID,
        request: DocumentPermissionsUpdateRequest,
    ) -> DocumentDetailResponse:
        """Replace explicit permissions (and optionally access_level) on a document."""
        await self._authz.require_active_admin(actor)
        document = await self._repo.get_by_id_with_permissions(document_id)
        if document is None:
            raise NotFoundError("Document not found.")

        next_access = (
            request.access_level.value
            if request.access_level is not None
            else document.access_level
        )
        next_dept = (
            request.department_id
            if request.access_level == DocumentAccessLevel.DEPARTMENT
            else (
                request.department_id
                if request.department_id is not None
                else document.department_id
            )
        )
        if next_access == DocumentAccessLevel.DEPARTMENT.value and next_dept is None:
            raise ValidationError("department_id is required when access_level is 'department'.")
        if (
            next_access in {DocumentAccessLevel.ROLE.value, DocumentAccessLevel.RESTRICTED.value}
            and not request.permissions
        ):
            raise ValidationError(
                "At least one explicit permission grant is required for "
                "'role' or 'restricted' documents."
            )

        await self._validate_grant_targets(request.permissions)
        document.access_level = next_access
        document.department_id = (
            next_dept if next_access == DocumentAccessLevel.DEPARTMENT.value else None
        )
        perm_rows = self._build_permission_rows(document.id, request.permissions)
        await self._repo.replace_permissions(document.id, perm_rows)

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="kb.document.permissions_updated",
            category="permission",
            outcome="success",
            resource_type="document",
            resource_id=str(document.id),
            details={"access_level": document.access_level, "grant_count": len(perm_rows)},
        )
        await self._session.commit()
        reloaded = await self._repo.get_by_id_with_permissions(document.id)
        assert reloaded is not None  # noqa: S101
        return DocumentDetailResponse.model_validate(reloaded)

    async def archive_document(
        self,
        actor: ActorContext,
        document_id: uuid.UUID,
    ) -> DocumentDetailResponse:
        """Archive a document so it is excluded from active retrieval."""
        await self._authz.require_active_admin(actor)
        document = await self._repo.get_by_id_with_permissions(document_id)
        if document is None:
            raise NotFoundError("Document not found.")

        document.status = "archived"
        document.is_latest = False
        document.archived_at = datetime.now(UTC)

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="kb.document.archived",
            category="admin",
            outcome="success",
            resource_type="document",
            resource_id=str(document.id),
            details={"version": document.version},
        )
        await self._session.commit()
        reloaded = await self._repo.get_by_id_with_permissions(document.id)
        assert reloaded is not None  # noqa: S101
        return DocumentDetailResponse.model_validate(reloaded)

    async def list_documents(
        self,
        actor: ActorContext,
        *,
        access_level: DocumentAccessLevel | None = None,
        department_id: uuid.UUID | None = None,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> DocumentListResponse:
        """List documents authorized for the actor, or all metadata for Admins."""
        if include_archived:
            await self._authz.require_active_admin(actor)
            items, total = await self._repo.list_all_for_admin(
                access_level=access_level.value if access_level else None,
                include_archived=True,
                latest_only=False,
                limit=limit,
                offset=offset,
            )
        else:
            scope = await self._authz.get_live_principal_scope(actor.user_id)
            items, total = await self._repo.list_authorized_documents(
                scope,
                access_level=access_level.value if access_level else None,
                department_id=department_id,
                limit=limit,
                offset=offset,
            )
        return DocumentListResponse(
            items=[DocumentSummaryResponse.model_validate(doc) for doc in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_document_permissions(
        self,
        actor: ActorContext,
        document_id: uuid.UUID,
    ) -> DocumentPermissionsReadResponse:
        """Return permission metadata only for an Admin (works for restricted docs)."""
        await self._authz.require_active_admin(actor)
        document = await self._repo.get_by_id_with_permissions(document_id)
        if document is None:
            raise NotFoundError("Document not found.")
        return DocumentPermissionsReadResponse(
            document_id=document.id,
            access_level=DocumentAccessLevel(document.access_level),
            department_id=document.department_id,
            permissions=[
                DocumentPermissionResponse.model_validate(perm)
                for perm in document.permissions
            ],
        )

    async def get_document(
        self,
        actor: ActorContext,
        document_id: uuid.UUID,
    ) -> DocumentDetailResponse:
        """Fetch a single document if the actor is authorized to read it."""
        scope = await self._authz.get_live_principal_scope(actor.user_id)
        document = await self._repo.get_authorized_by_id(document_id, scope)
        if document is None:
            raise NotFoundError("Document not found.")
        return DocumentDetailResponse.model_validate(document)

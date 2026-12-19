"""Repositories for Knowledge Base documents, permissions, vector chunks, and policies."""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import ColumnElement, delete, exists, false, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.knowledge import (
    CompanyPolicy,
    Document,
    DocumentChunk,
    DocumentPermission,
)
from app.repositories.base import BaseRepository


@dataclass(frozen=True, slots=True)
class KnowledgePrincipalScope:
    """Live DB-verified principal scope used for SQL-level document filtering."""

    user_id: uuid.UUID
    role_ids: frozenset[uuid.UUID] = frozenset()
    department_ids: frozenset[uuid.UUID] = frozenset()
    can_read_all_department_docs: bool = False


def build_document_read_predicate(scope: KnowledgePrincipalScope) -> ColumnElement[bool]:
    """Build SQL WHERE predicate enforcing public/department/role/restricted rules.

    Note: Administrators are NOT automatically exempt for restricted documents;
    every restricted document requires an explicit user, active role, or active
    department grant in document_permissions.
    """
    grant_clauses: list[ColumnElement[bool]] = [
        DocumentPermission.user_id == scope.user_id,
    ]
    if scope.role_ids:
        grant_clauses.append(DocumentPermission.role_id.in_(scope.role_ids))
    if scope.department_ids:
        grant_clauses.append(DocumentPermission.department_id.in_(scope.department_ids))

    has_explicit_grant = exists(
        select(DocumentPermission.id).where(
            DocumentPermission.document_id == Document.id,
            or_(*grant_clauses),
        )
    )

    if scope.can_read_all_department_docs:
        dept_clause: ColumnElement[bool] = Document.access_level == "department"
    elif scope.department_ids:
        dept_clause = (Document.access_level == "department") & (
            Document.department_id.in_(scope.department_ids)
        )
    else:
        dept_clause = false()

    return or_(
        Document.access_level == "public",
        dept_clause,
        (Document.access_level == "role") & has_explicit_grant,
        (Document.access_level == "restricted") & has_explicit_grant,
    )


class DocumentRepository(BaseRepository[Document]):
    """Data-access operations for Knowledge Base documents and permissions."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Document)

    async def create_document(self, document: Document) -> Document:
        """Persist a new Document row."""
        return await self.add(document)

    async def get_by_id_with_permissions(self, document_id: uuid.UUID) -> Document | None:
        """Fetch a document with its explicit DocumentPermission rows."""
        stmt = (
            select(Document)
            .options(selectinload(Document.permissions))
            .where(Document.id == document_id)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_authorized_by_id(
        self,
        document_id: uuid.UUID,
        scope: KnowledgePrincipalScope,
    ) -> Document | None:
        """Fetch a ready document only if the principal is authorized to read it."""
        stmt = (
            select(Document)
            .options(selectinload(Document.permissions))
            .where(
                Document.id == document_id,
                Document.status == "ready",
                build_document_read_predicate(scope),
            )
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_active_sha256(self, sha256: str) -> Document | None:
        """Return active (non-archived) document matching the SHA-256 digest, if any."""
        stmt = select(Document).where(
            Document.sha256 == sha256,
            Document.status != "archived",
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_latest_in_group(self, version_group_id: uuid.UUID) -> Document | None:
        """Return the current latest document in a version group."""
        stmt = select(Document).where(
            Document.version_group_id == version_group_id,
            Document.is_latest.is_(True),
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_versions(self, version_group_id: uuid.UUID) -> list[Document]:
        """List all versions in a version group ordered newest first."""
        stmt = (
            select(Document)
            .where(Document.version_group_id == version_group_id)
            .order_by(Document.version.desc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def clear_latest_in_group(self, version_group_id: uuid.UUID) -> None:
        """Clear is_latest=True on existing versions in a version group."""
        stmt = (
            update(Document)
            .where(
                Document.version_group_id == version_group_id,
                Document.is_latest.is_(True),
            )
            .values(is_latest=False)
        )
        await self._session.execute(stmt)

    async def replace_permissions(
        self,
        document_id: uuid.UUID,
        permissions: Sequence[DocumentPermission],
    ) -> list[DocumentPermission]:
        """Replace explicit DocumentPermission grants for a document."""
        await self._session.execute(
            delete(DocumentPermission).where(DocumentPermission.document_id == document_id)
        )
        for perm in permissions:
            self._session.add(perm)
        await self._session.flush()
        return list(permissions)

    async def list_authorized_documents(
        self,
        scope: KnowledgePrincipalScope,
        *,
        include_archived: bool = False,
        latest_only: bool = True,
        access_level: str | None = None,
        department_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Document], int]:
        """List documents the principal is authorized to read."""
        filters: list[ColumnElement[bool]] = [build_document_read_predicate(scope)]
        if not include_archived:
            filters.append(Document.status == "ready")
        if latest_only:
            filters.append(Document.is_latest.is_(True))
        if access_level is not None:
            filters.append(Document.access_level == access_level)
        if department_id is not None:
            filters.append(Document.department_id == department_id)

        count_stmt = select(func.count(Document.id)).where(*filters)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(Document)
            .options(selectinload(Document.permissions))
            .where(*filters)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

    async def list_all_for_admin(
        self,
        *,
        status: str | None = None,
        access_level: str | None = None,
        include_archived: bool = False,
        latest_only: bool = True,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Document], int]:
        """List document metadata for administrative management."""
        filters: list[ColumnElement[bool]] = []
        if status is not None:
            filters.append(Document.status == status)
        elif not include_archived:
            filters.append(Document.status != "archived")
        if latest_only:
            filters.append(Document.is_latest.is_(True))
        if access_level is not None:
            filters.append(Document.access_level == access_level)

        count_stmt = select(func.count(Document.id)).where(*filters)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(Document)
            .options(selectinload(Document.permissions))
            .where(*filters)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total


class KnowledgeChunkRepository(BaseRepository[DocumentChunk]):
    """Data-access operations for chunk storage and SQL-filtered vector retrieval."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, DocumentChunk)

    async def bulk_create(self, chunks: Sequence[DocumentChunk]) -> list[DocumentChunk]:
        """Insert a batch of DocumentChunk rows and flush."""
        self._session.add_all(list(chunks))
        await self._session.flush()
        return list(chunks)

    async def delete_by_document(self, document_id: uuid.UUID) -> int:
        """Delete all chunks belonging to a document."""
        result = await self._session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
        )
        return int(getattr(result, "rowcount", 0) or 0)

    async def search_authorized_chunks(
        self,
        *,
        query_embedding: list[float],
        scope: KnowledgePrincipalScope,
        query_text: str | None = None,
        top_k: int = 5,
        department_id: uuid.UUID | None = None,
        access_level: str | None = None,
        document_id: uuid.UUID | None = None,
        rrf_k: int = 60,
    ) -> list[tuple[DocumentChunk, Document, float, float]]:
        """Execute permission-filtered hybrid retrieval (pgvector + FTS) with RRF.

        Authorization, ready status, and is_latest filters are applied BEFORE
        ranking and LIMIT in both candidate queries so unauthorized chunks never
        displace authorized results or leak existence. Returns (chunk, document,
        vector_similarity_score, rrf_score) ordered by RRF descending.
        """
        distance_expr = DocumentChunk.embedding.cosine_distance(query_embedding)
        similarity_expr = (1.0 - distance_expr).label("similarity_score")

        filters: list[ColumnElement[bool]] = [
            Document.status == "ready",
            Document.is_latest.is_(True),
            build_document_read_predicate(scope),
        ]
        if department_id is not None:
            filters.append(Document.department_id == department_id)
        if access_level is not None:
            filters.append(Document.access_level == access_level)
        if document_id is not None:
            filters.append(Document.id == document_id)

        candidate_limit = min(max(top_k * 4, 20), 100)

        vec_stmt = (
            select(DocumentChunk, Document, similarity_expr)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(*filters)
            .order_by(distance_expr.asc(), DocumentChunk.id.asc())
            .limit(candidate_limit)
        )
        vec_rows = (await self._session.execute(vec_stmt)).all()

        fts_rows: Sequence[object] = ()
        cleaned_query = (query_text or "").strip()
        if cleaned_query and re.search(r"[A-Za-z0-9]", cleaned_query):
            ts_query = func.plainto_tsquery("english", cleaned_query)
            fts_rank_expr = func.ts_rank_cd(DocumentChunk.content_tsv, ts_query).label("fts_rank")
            fts_stmt = (
                select(DocumentChunk, Document, similarity_expr, fts_rank_expr)
                .join(Document, Document.id == DocumentChunk.document_id)
                .where(*filters, DocumentChunk.content_tsv.op("@@")(ts_query))
                .order_by(fts_rank_expr.desc(), DocumentChunk.id.asc())
                .limit(candidate_limit)
            )
            fts_rows = (await self._session.execute(fts_stmt)).all()

        candidates: dict[uuid.UUID, tuple[DocumentChunk, Document, float]] = {}
        vec_ranks: dict[uuid.UUID, int] = {}
        fts_ranks: dict[uuid.UUID, int] = {}

        for rank, row in enumerate(vec_rows, start=1):
            chunk: DocumentChunk = row[0]
            doc: Document = row[1]
            vec_score = float(row[2])
            candidates[chunk.id] = (chunk, doc, vec_score)
            vec_ranks[chunk.id] = rank

        for rank, fts_row in enumerate(fts_rows, start=1):
            chunk = fts_row[0]  # type: ignore[index]
            doc = fts_row[1]  # type: ignore[index]
            vec_score = float(fts_row[2])  # type: ignore[index]
            candidates.setdefault(chunk.id, (chunk, doc, vec_score))
            fts_ranks[chunk.id] = rank

        fused: list[tuple[DocumentChunk, Document, float, float]] = []
        for chunk_id, (chunk, doc, vec_score) in candidates.items():
            rrf_score = 0.0
            if chunk_id in vec_ranks:
                rrf_score += 1.0 / (rrf_k + vec_ranks[chunk_id])
            if chunk_id in fts_ranks:
                rrf_score += 1.0 / (rrf_k + fts_ranks[chunk_id])
            fused.append((chunk, doc, vec_score, rrf_score))

        fused.sort(key=lambda item: (-item[3], -item[2], str(item[0].id)))
        return fused[:top_k]


class PolicyRepository(BaseRepository[CompanyPolicy]):
    """Data-access operations for enterprise CompanyPolicy records."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, CompanyPolicy)

    async def create_policy(self, policy: CompanyPolicy) -> CompanyPolicy:
        """Persist a new CompanyPolicy row."""
        return await self.add(policy)

    async def get_by_code(self, code: str) -> CompanyPolicy | None:
        """Look up a policy by its unique code."""
        stmt = select(CompanyPolicy).where(CompanyPolicy.code == code)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_policies(
        self,
        *,
        active_only: bool = True,
        category: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[CompanyPolicy], int]:
        """List company policies with optional active and category filters."""
        filters: list[ColumnElement[bool]] = []
        if active_only:
            filters.append(CompanyPolicy.is_active.is_(True))
        if category is not None:
            filters.append(CompanyPolicy.category == category)

        count_stmt = select(func.count(CompanyPolicy.id)).where(*filters)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(CompanyPolicy)
            .where(*filters)
            .order_by(CompanyPolicy.code.asc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        return items, total

"""Permission-filtered vector retrieval service for EnterpriseOS Knowledge Base."""

from __future__ import annotations

import hashlib
import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.rag.embeddings import (
    EmbeddingProvider,
    EmbeddingUnavailableError,
    get_embedding_provider,
)
from app.repositories.knowledge_repository import KnowledgeChunkRepository
from app.schemas.knowledge import (
    RetrievalQueryRequest,
    RetrievalResponse,
    RetrievedChunkResponse,
)
from app.security.context import ActorContext
from app.services.audit_service import AuditService
from app.services.exceptions import ServiceUnavailableError
from app.services.knowledge_authz import KnowledgeAuthorizationService


class RetrievalService:
    """Executes live-authorized, SQL-filtered vector retrieval with safe auditing."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        embedder: EmbeddingProvider | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._authz = KnowledgeAuthorizationService(session)
        self._chunk_repo = KnowledgeChunkRepository(session)
        self._audit = AuditService(session)
        self._embedder = embedder or get_embedding_provider(self._settings)

    async def retrieve(
        self,
        actor: ActorContext,
        request: RetrievalQueryRequest,
    ) -> RetrievalResponse:
        """Embed query, enforce live DB permissions in SQL, and audit retrieval."""
        started = time.perf_counter()
        scope = await self._authz.get_live_principal_scope(actor.user_id)
        query_text = request.query.strip()
        try:
            query_embedding = self._embedder.embed_text(query_text)
        except EmbeddingUnavailableError as exc:
            raise ServiceUnavailableError(str(exc)) from exc

        rows = await self._chunk_repo.search_authorized_chunks(
            query_embedding=query_embedding,
            scope=scope,
            query_text=query_text,
            top_k=request.top_k,
            department_id=request.department_id,
            access_level=request.access_level.value if request.access_level else None,
            document_id=request.document_id,
        )

        hits = [
            RetrievedChunkResponse(
                chunk_id=chunk.id,
                document_id=doc.id,
                document_title=doc.title,
                version=doc.version,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                score=round(vec_score, 6),
                rrf_score=round(rrf_score, 6),
            )
            for chunk, doc, vec_score, rrf_score in rows
        ]
        latency_ms = round((time.perf_counter() - started) * 1000.0, 3)

        query_sha256 = hashlib.sha256(query_text.encode("utf-8")).hexdigest()
        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="kb.retrieval.queried",
            category="user_action",
            outcome="success",
            resource_type="knowledge_base",
            resource_id=None,
            details={
                "query_sha256": query_sha256,
                "query_length": len(query_text),
                "top_k": request.top_k,
                "hit_count": len(hits),
                "latency_ms": latency_ms,
            },
        )
        await self._session.commit()

        return RetrievalResponse(
            query=query_text,
            hits=hits,
            latency_ms=latency_ms,
        )

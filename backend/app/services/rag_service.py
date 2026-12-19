"""Grounded RAG orchestration service with untrusted context and citation validation."""

from __future__ import annotations

import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.rag.context import RetrievedChunkContext, synthesize_grounded_answer
from app.rag.embeddings import EmbeddingProvider
from app.schemas.knowledge import (
    RAGCitationResponse,
    RAGQueryRequest,
    RAGQueryResponse,
    RetrievalQueryRequest,
)
from app.security.context import ActorContext
from app.services.retrieval_service import RetrievalService


class RAGService:
    """Orchestrates permission-filtered retrieval and grounded offline RAG synthesis."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        embedder: EmbeddingProvider | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._retrieval = RetrievalService(
            session,
            settings=self._settings,
            embedder=embedder,
        )

    async def answer_query(
        self,
        actor: ActorContext,
        request: RAGQueryRequest,
    ) -> RAGQueryResponse:
        """Retrieve authorized chunks, check confidence, and return a cited grounded answer."""
        started = time.perf_counter()
        retrieval = await self._retrieval.retrieve(
            actor,
            RetrievalQueryRequest(
                query=request.query,
                top_k=request.top_k,
                department_id=request.department_id,
                access_level=request.access_level,
            ),
        )

        chunk_contexts = [
            RetrievedChunkContext(
                chunk_id=hit.chunk_id,
                document_id=hit.document_id,
                document_title=hit.document_title,
                version=hit.version,
                page_number=hit.page_number,
                chunk_index=hit.chunk_index,
                content=hit.content,
                score=hit.score,
            )
            for hit in retrieval.hits
        ]

        threshold = (
            request.min_similarity_score
            if request.min_similarity_score is not None
            else self._settings.rag_min_similarity_score
        )
        synthesis = synthesize_grounded_answer(
            query=retrieval.query,
            chunks=chunk_contexts,
            min_similarity_score=threshold,
            max_context_tokens=self._settings.rag_max_context_tokens,
        )
        total_latency_ms = round((time.perf_counter() - started) * 1000.0, 3)

        return RAGQueryResponse(
            query=retrieval.query,
            answer=synthesis.answer,
            citations=[
                RAGCitationResponse(
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    document_title=c.document_title,
                    version=c.version,
                    page_number=c.page_number,
                    score=c.score,
                    snippet=c.snippet,
                )
                for c in synthesis.citations
            ],
            confidence=synthesis.confidence,
            is_fallback=synthesis.is_fallback,
            latency_ms=total_latency_ms,
        )

"""Knowledge Base RAG Q&A endpoint (/api/v1/knowledge)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.config import Settings, get_settings
from app.core.database import get_db_session
from app.core.redis import get_redis_client
from app.schemas.knowledge import KnowledgeQueryRequest, RAGQueryRequest, RAGQueryResponse
from app.security.client_ip import resolve_client_ip
from app.security.context import ActorContext
from app.security.rate_limit import enforce_knowledge_query_rate_limit
from app.services.rag_service import RAGService

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

ActorDep = Annotated[ActorContext, Depends(get_actor_context)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
RedisDep = Annotated[Redis, Depends(get_redis_client)]


@router.post("/query", response_model=RAGQueryResponse)
async def query_knowledge_base(
    payload: KnowledgeQueryRequest,
    request: Request,
    actor: ActorDep,
    session: SessionDep,
    settings: SettingsDep,
    redis_client: RedisDep,
) -> RAGQueryResponse:
    """Answer a natural-language question using permission-filtered RAG retrieval."""
    peer_ip = request.client.host if request.client is not None else None
    client_ip = resolve_client_ip(
        peer_ip,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        x_real_ip=request.headers.get("x-real-ip"),
        trusted_proxy_cidrs=settings.trusted_proxy_cidrs,
    )
    await enforce_knowledge_query_rate_limit(
        redis_client,
        user_id=actor.user_id,
        client_ip=client_ip,
        settings=settings,
    )
    rag_request = RAGQueryRequest(
        query=payload.query,
        top_k=payload.top_k,
        department_id=payload.department_id,
        access_level=payload.access_level,
        min_similarity_score=None,
    )
    return await RAGService(session, settings=settings).answer_query(actor, rag_request)

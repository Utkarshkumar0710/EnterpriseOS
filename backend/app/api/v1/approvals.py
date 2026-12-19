"""FastAPI router for Human-in-the-Loop approval inbox and decisions."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.redis import get_redis_client
from app.schemas.approval import (
    ApprovalDecisionCreateRequest,
    ApprovalDecisionResultResponse,
    ApprovalRequestDetailResponse,
    ApprovalRequestSummaryResponse,
)
from app.schemas.common import PaginatedResponse
from app.security.context import ActorContext
from app.security.rate_limit import enforce_approval_decision_rate_limit
from app.services.approval_service import ApprovalService

router = APIRouter(prefix="/approvals", tags=["approvals"])


def _get_approval_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ApprovalService:
    return ApprovalService(session)


@router.get(
    "",
    response_model=PaginatedResponse[ApprovalRequestSummaryResponse],
    status_code=status.HTTP_200_OK,
)
async def list_approvals(
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[ApprovalService, Depends(_get_approval_service)],
    status_filter: Annotated[str | None, Query(alias="status", max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[ApprovalRequestSummaryResponse]:
    """List approval tasks for Manager (assigned) or Administrator (org-wide).

    Plain Employees receive HTTP 403.
    """
    return await service.list_approvals(
        actor,
        status=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{approval_id}",
    response_model=ApprovalRequestDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def get_approval(
    approval_id: uuid.UUID,
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[ApprovalService, Depends(_get_approval_service)],
) -> ApprovalRequestDetailResponse:
    """Retrieve approval detail (403 for Employees; 404 for unauthorized Managers)."""
    return await service.get_approval(actor, approval_id)


@router.post(
    "/{approval_id}/decision",
    response_model=ApprovalDecisionResultResponse,
    status_code=status.HTTP_200_OK,
)
async def decide_approval(
    approval_id: uuid.UUID,
    payload: ApprovalDecisionCreateRequest,
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[ApprovalService, Depends(_get_approval_service)],
    redis_client: Annotated[Redis, Depends(get_redis_client)],
) -> ApprovalDecisionResultResponse:
    """Approve or reject an assigned approval task with immutable decision & grant."""
    await enforce_approval_decision_rate_limit(
        redis_client,
        user_id=actor.user_id,
        settings=get_settings(),
    )
    return await service.decide_approval(actor, approval_id, payload)

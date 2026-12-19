"""FastAPI router for governed enterprise access requests."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.database import get_db_session
from app.schemas.access_request import (
    AccessRequestCreateInput,
    AccessRequestDetailResponse,
    AccessRequestResponse,
    AccessResourceListResponse,
)
from app.schemas.common import PaginatedResponse
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.services.access_request_service import AccessRequestService

router = APIRouter(prefix="/access-requests", tags=["access-requests"])


def _get_access_request_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AccessRequestService:
    return AccessRequestService(session, opa_client=OPAClient())


@router.get(
    "/resources",
    response_model=AccessResourceListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_requestable_resources(
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[AccessRequestService, Depends(_get_access_request_service)],
) -> AccessResourceListResponse:
    """List curated enterprise resources eligible for access requests."""
    return await service.list_resources(actor)


@router.post(
    "",
    response_model=AccessRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_access_request(
    payload: AccessRequestCreateInput,
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[AccessRequestService, Depends(_get_access_request_service)],
) -> AccessRequestResponse:
    """Create a pending access request and assign an eligible human approver."""
    return await service.create_pending_request(actor, payload)


@router.get(
    "",
    response_model=PaginatedResponse[AccessRequestResponse],
    status_code=status.HTTP_200_OK,
)
async def list_access_requests(
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[AccessRequestService, Depends(_get_access_request_service)],
    status_filter: Annotated[str | None, Query(alias="status", max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[AccessRequestResponse]:
    """List access requests scoped to requester, manager direct reports, or admin."""
    return await service.list_requests(
        actor,
        status=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{request_id}",
    response_model=AccessRequestDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def get_access_request(
    request_id: uuid.UUID,
    actor: Annotated[ActorContext, Depends(get_actor_context)],
    service: Annotated[AccessRequestService, Depends(_get_access_request_service)],
) -> AccessRequestDetailResponse:
    """Retrieve access request detail (404 when unauthorized or nonexistent)."""
    return await service.get_request(actor, request_id)

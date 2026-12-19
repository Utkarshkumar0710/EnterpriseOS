"""Enterprise Company Policy endpoints (/api/v1/policies)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.database import get_db_session
from app.schemas.knowledge import (
    PolicyCategory,
    PolicyCreateRequest,
    PolicyListResponse,
    PolicyResponse,
    PolicyUpdateRequest,
)
from app.security.context import ActorContext
from app.services.policy_service import PolicyService

router = APIRouter(prefix="/policies", tags=["policies"])

ActorDep = Annotated[ActorContext, Depends(get_actor_context)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


@router.get("", response_model=PolicyListResponse)
async def list_policies(
    actor: ActorDep,
    session: SessionDep,
    active_only: bool = True,
    category: PolicyCategory | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PolicyListResponse:
    """List company policies for any active authenticated user."""
    return await PolicyService(session).list_policies(
        actor,
        active_only=active_only,
        category=category,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=PolicyResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_policy(
    payload: PolicyCreateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> PolicyResponse:
    """Create a new enterprise company policy (Admin only)."""
    return await PolicyService(session).create_policy(actor, payload)


@router.patch("/{policy_id}", response_model=PolicyResponse)
async def update_policy(
    policy_id: uuid.UUID,
    payload: PolicyUpdateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> PolicyResponse:
    """Update an enterprise company policy and increment version on edits (Admin only)."""
    return await PolicyService(session).update_policy(actor, policy_id, payload)

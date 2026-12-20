"""Department query and admin management endpoints (/api/v1/departments)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.database import get_db_session
from app.schemas.department import (
    DepartmentCreateRequest,
    DepartmentResponse,
    DepartmentUpdateRequest,
)
from app.security.context import ActorContext
from app.services.department_service import DepartmentService

router = APIRouter(prefix="/departments", tags=["departments"])

ActorDep = Annotated[ActorContext, Depends(get_actor_context)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


@router.get("", response_model=list[DepartmentResponse])
async def list_departments(
    actor: ActorDep,
    session: SessionDep,
    is_active: bool | None = None,
) -> list[DepartmentResponse]:
    """List organizational departments, employee counts, and teams."""
    service = DepartmentService(session)
    return await service.list_departments(actor, is_active=is_active)


@router.post("", response_model=DepartmentResponse, status_code=status.HTTP_201_CREATED)
async def create_department(
    payload: DepartmentCreateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> DepartmentResponse:
    """Create a new organizational department (Administrator only)."""
    service = DepartmentService(session)
    return await service.create_department(actor, payload)


@router.get("/{department_id}", response_model=DepartmentResponse)
async def get_department(
    department_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
) -> DepartmentResponse:
    """Retrieve a single department and its teams."""
    service = DepartmentService(session)
    return await service.get_department(actor, department_id)


@router.patch("/{department_id}", response_model=DepartmentResponse)
async def update_department(
    department_id: uuid.UUID,
    payload: DepartmentUpdateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> DepartmentResponse:
    """Update department metadata, head user, or active state (Administrator only)."""
    service = DepartmentService(session)
    return await service.update_department(actor, department_id, payload)


@router.delete("/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_department(
    department_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
) -> Response:
    """Delete an empty department with no assigned employees or teams (Administrator only)."""
    service = DepartmentService(session)
    await service.delete_department(actor, department_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

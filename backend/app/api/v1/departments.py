"""Department query endpoints (/api/v1/departments)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.database import get_db_session
from app.schemas.department import DepartmentResponse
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
    """List organizational departments and their teams."""
    service = DepartmentService(session)
    return await service.list_departments(actor, is_active=is_active)


@router.get("/{department_id}", response_model=DepartmentResponse)
async def get_department(
    department_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
) -> DepartmentResponse:
    """Retrieve a single department and its teams."""
    service = DepartmentService(session)
    return await service.get_department(actor, department_id)

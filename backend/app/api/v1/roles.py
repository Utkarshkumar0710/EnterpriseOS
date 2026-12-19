"""Role catalog endpoints (/api/v1/roles)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.database import get_db_session
from app.schemas.department import RoleResponse
from app.security.context import ActorContext
from app.services.role_service import RoleService

router = APIRouter(prefix="/roles", tags=["roles"])

ActorDep = Annotated[ActorContext, Depends(get_actor_context)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


@router.get("", response_model=list[RoleResponse])
async def list_roles(
    actor: ActorDep,
    session: SessionDep,
) -> list[RoleResponse]:
    """List available system roles."""
    service = RoleService(session)
    return await service.list_roles(actor)

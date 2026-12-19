"""Identity & employee management endpoints (/api/v1/users)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.database import get_db_session
from app.schemas.common import PaginatedResponse
from app.schemas.user import (
    UserCreateRequest,
    UserDepartmentsUpdateRequest,
    UserListItemResponse,
    UserResponse,
    UserRolesUpdateRequest,
    UserUpdateRequest,
)
from app.security.context import ActorContext
from app.services.department_service import DepartmentService
from app.services.role_service import RoleService
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["users"])

ActorDep = Annotated[ActorContext, Depends(get_actor_context)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


@router.get("", response_model=PaginatedResponse[UserListItemResponse])
async def list_users(
    actor: ActorDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    is_active: bool | None = None,
    department_id: uuid.UUID | None = None,
    role: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> PaginatedResponse[UserListItemResponse]:
    """List and search employees with pagination."""
    service = UserService(session)
    return await service.list_users(
        actor,
        limit=limit,
        offset=offset,
        is_active=is_active,
        department_id=department_id,
        role_name=role,
        q=q,
    )


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> UserResponse:
    """Admin-only provisioning of a new employee account."""
    service = UserService(session)
    return await service.create_user(actor, payload)


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
) -> UserResponse:
    """Retrieve a sanitized employee profile."""
    service = UserService(session)
    return await service.get_user(actor, user_id)


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> UserResponse:
    """Update basic employee profile details and manager assignment."""
    service = UserService(session)
    return await service.update_user(actor, user_id, payload)


@router.post("/{user_id}/deactivate", response_model=UserResponse)
async def deactivate_user(
    user_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
) -> UserResponse:
    """Deactivate an employee account and record actor and timestamp."""
    service = UserService(session)
    return await service.deactivate_user(actor, user_id)


@router.post("/{user_id}/activate", response_model=UserResponse)
async def activate_user(
    user_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
) -> UserResponse:
    """Reactivate a deactivated employee account."""
    service = UserService(session)
    return await service.activate_user(actor, user_id)


@router.put("/{user_id}/roles", response_model=UserResponse)
async def update_user_roles(
    user_id: uuid.UUID,
    payload: UserRolesUpdateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> UserResponse:
    """Replace a user's roles and primary role."""
    service = RoleService(session)
    return await service.update_user_roles(actor, user_id, payload)


@router.put("/{user_id}/departments", response_model=UserResponse)
async def update_user_departments(
    user_id: uuid.UUID,
    payload: UserDepartmentsUpdateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> UserResponse:
    """Replace a user's department and team memberships."""
    service = DepartmentService(session)
    return await service.update_user_departments(actor, user_id, payload)

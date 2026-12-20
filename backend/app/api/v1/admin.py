"""Administrator governance, monitoring, audit, and system settings endpoints (/api/v1/admin)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.database import get_db_session
from app.schemas.admin import (
    AdminSettingUpdateRequest,
    AdminSystemSettingsResponse,
    AdminWorkflowDetailResponse,
    AdminWorkflowSummaryResponse,
    AgentDirectoryResponse,
    AuditLogItemResponse,
    EditableSystemSettingItem,
)
from app.schemas.common import PaginatedResponse
from app.security.context import ActorContext
from app.services.admin_service import AdminService

router = APIRouter(prefix="/admin", tags=["admin"])

ActorDep = Annotated[ActorContext, Depends(get_actor_context)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


@router.get("/agents", response_model=AgentDirectoryResponse)
async def get_agents_overview(
    actor: ActorDep,
    session: SessionDep,
) -> AgentDirectoryResponse:
    """List governed AI agents, static tool allowlists, and measured runtime stats (Admin only)."""
    return await AdminService(session).get_agents_overview(actor)


@router.get("/workflows", response_model=PaginatedResponse[AdminWorkflowSummaryResponse])
async def list_workflows(
    actor: ActorDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: str | None = None,
    agent: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> PaginatedResponse[AdminWorkflowSummaryResponse]:
    """List workflow executions with pagination and filters (Admin only)."""
    return await AdminService(session).list_workflows(
        actor,
        limit=limit,
        offset=offset,
        status=status,
        agent=agent,
        q=q,
    )


@router.get("/workflows/{workflow_id}", response_model=AdminWorkflowDetailResponse)
async def get_workflow_detail(
    workflow_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
) -> AdminWorkflowDetailResponse:
    """Retrieve workflow execution metadata and tool steps (Admin only)."""
    return await AdminService(session).get_workflow_detail(actor, workflow_id)


@router.get("/audit-logs", response_model=PaginatedResponse[AuditLogItemResponse])
async def list_audit_logs(
    actor: ActorDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    actor_user_id: uuid.UUID | None = None,
    action: str | None = None,
    category: str | None = None,
    outcome: str | None = None,
    resource_type: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> PaginatedResponse[AuditLogItemResponse]:
    """List immutable audit log events with filtering and redaction (Admin only)."""
    return await AdminService(session).list_audit_logs(
        actor,
        limit=limit,
        offset=offset,
        actor_user_id=actor_user_id,
        action=action,
        category=category,
        outcome=outcome,
        resource_type=resource_type,
        date_from=date_from,
        date_to=date_to,
        q=q,
    )


@router.get("/settings", response_model=AdminSystemSettingsResponse)
async def get_system_settings(
    actor: ActorDep,
    session: SessionDep,
) -> AdminSystemSettingsResponse:
    """Return sanitized system configuration and live dependency health (Admin only)."""
    return await AdminService(session).get_system_settings(actor)


@router.put("/settings/{key}", response_model=EditableSystemSettingItem)
async def update_system_setting(
    key: str,
    payload: AdminSettingUpdateRequest,
    actor: ActorDep,
    session: SessionDep,
) -> EditableSystemSettingItem:
    """Update an allowlisted non-secret operational display setting (Admin only)."""
    return await AdminService(session).update_system_setting(actor, key, payload)

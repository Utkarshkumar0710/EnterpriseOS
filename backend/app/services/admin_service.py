"""Administrator-only governance, monitoring, audit, and system settings service."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable
from datetime import datetime
from typing import Any, cast

import httpx
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.models.audit import AuditLog
from app.models.workflows import ToolExecution, WorkflowExecution
from app.repositories.audit_repository import AuditRepository
from app.repositories.settings_repository import SettingsRepository
from app.repositories.workflow_repository import AdminWorkflowQueryRepository
from app.schemas.admin import (
    AdminSettingUpdateRequest,
    AdminSystemSettingsResponse,
    AdminToolExecutionResponse,
    AdminWorkflowDetailResponse,
    AdminWorkflowSummaryResponse,
    AgentDirectoryItem,
    AgentDirectoryResponse,
    AgentRuntimeStats,
    AgentToolMetadata,
    AuditLogItemResponse,
    EditableSystemSettingItem,
    ServiceDependencyHealth,
)
from app.schemas.common import PaginatedResponse
from app.security.context import ActorContext
from app.services.audit_service import AuditService
from app.services.exceptions import AuthorizationError, NotFoundError, ValidationError
from app.tools.registry import list_tool_definitions

_SENSITIVE_KEY_FRAGMENTS = (
    "password",
    "token",
    "secret",
    "hash",
    "authorization",
    "cookie",
    "credential",
    "api_key",
    "database_url",
    "redis_url",
)

_ALLOWED_EDITABLE_SETTING_KEYS = frozenset(
    {
        "organization.display_name",
        "assistant.welcome_banner",
        "support.sla_notice",
    }
)

_STATIC_AGENT_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "agent_name": "knowledge_agent",
        "display_name": "Knowledge Base Agent",
        "agent_type": "Retrieval-Augmented Q&A",
        "description": (
            "Answers policy and operational questions strictly from permission-filtered "
            "enterprise knowledge documents with verifiable citations."
        ),
        "responsibilities": [
            "Search authorized knowledge chunks via hybrid pgvector + FTS",
            "Return grounded responses with document citations",
            "Fall back safely when confidence is below threshold",
        ],
    },
    {
        "agent_name": "it_support_agent",
        "display_name": "IT Support Agent",
        "agent_type": "Service Desk Automation",
        "description": (
            "Assists employees and managers with creating and inspecting their own "
            "IT support tickets through OPA-governed ToolGateway calls."
        ),
        "responsibilities": [
            "Create IT support tickets after clarifying required fields",
            "List and inspect actor-authorized support tickets",
            "Respect internal-note isolation (never exposes admin internal notes)",
        ],
    },
    {
        "agent_name": "access_request_agent",
        "display_name": "Access Request Agent",
        "agent_type": "Governed Access Intake",
        "description": (
            "Lists curated enterprise resources and submits pending-only access requests. "
            "Cannot approve requests or grant permissions."
        ),
        "responsibilities": [
            "List curated requestable enterprise resources",
            "Create pending access requests linked to human approval workflows",
            "Enforce human-in-the-loop approval before any provisioning",
        ],
    },
)


def _redact_sensitive(value: Any) -> Any:
    """Recursively redact sensitive keys in audit details."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(frag in key_lower for frag in _SENSITIVE_KEY_FRAGMENTS):
                sanitized[str(k)] = "[REDACTED]"
            else:
                sanitized[str(k)] = _redact_sensitive(v)
        return sanitized
    if isinstance(value, list):
        return [_redact_sensitive(item) for item in value]
    return value


def _duration_ms(started_at: datetime, completed_at: datetime | None) -> float | None:
    if completed_at is None:
        return None
    return round(max(0.0, (completed_at - started_at).total_seconds() * 1000.0), 2)


def _to_workflow_summary(
    wf: WorkflowExecution, actor_email: str | None
) -> AdminWorkflowSummaryResponse:
    return AdminWorkflowSummaryResponse(
        id=wf.id,
        conversation_id=wf.conversation_id,
        actor_user_id=wf.actor_user_id,
        actor_email=actor_email,
        status=wf.status,
        selected_agent=wf.selected_agent,
        error_code=wf.error_code,
        started_at=wf.started_at,
        completed_at=wf.completed_at,
        duration_ms=_duration_ms(wf.started_at, wf.completed_at),
    )


def _to_tool_step(tool: ToolExecution) -> AdminToolExecutionResponse:
    err_code = None
    if isinstance(tool.metadata_json, dict):
        raw_err = tool.metadata_json.get("error_code")
        err_code = str(raw_err) if raw_err is not None else None
    return AdminToolExecutionResponse(
        id=tool.id,
        agent_name=tool.agent_name,
        tool_name=tool.tool_name,
        outcome=tool.outcome,
        latency_ms=tool.latency_ms,
        started_at=tool.created_at,
        completed_at=tool.completed_at,
        error_code=err_code,
    )


def _to_audit_item(row: AuditLog, actor_email: str | None) -> AuditLogItemResponse:
    raw_details = _redact_sensitive(row.details) if row.details is not None else None
    return AuditLogItemResponse(
        id=row.id,
        occurred_at=row.occurred_at,
        actor_type=row.actor_type,
        actor_user_id=row.actor_user_id,
        actor_email=actor_email,
        actor_agent=row.actor_agent,
        action=row.action,
        category=row.category,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        outcome=row.outcome,
        request_id=row.request_id,
        workflow_execution_id=row.workflow_execution_id,
        ip_address=str(row.ip_address) if row.ip_address is not None else None,
        details=raw_details if isinstance(raw_details, dict) or raw_details is None else None,
    )


class AdminService:
    """Administrator-only service for agents, workflows, audit logs, and system settings."""

    def __init__(self, session: AsyncSession, *, settings: Settings | None = None) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._workflows = AdminWorkflowQueryRepository(session)
        self._audits = AuditRepository(session)
        self._system_settings = SettingsRepository(session)
        self._audit = AuditService(session)

    @staticmethod
    def _require_admin(actor: ActorContext) -> None:
        if not actor.is_admin:
            raise AuthorizationError("Administrator privileges are required.")

    async def get_agents_overview(self, actor: ActorContext) -> AgentDirectoryResponse:
        """Return static agent metadata paired with measured runtime workflow counts."""
        self._require_admin(actor)
        tools_by_agent: dict[str, list[AgentToolMetadata]] = {}
        for td in list_tool_definitions():
            tools_by_agent.setdefault(td.agent.value, []).append(
                AgentToolMetadata(
                    tool_name=td.name.value,
                    action=td.action,
                    resource_type=td.resource_type,
                    description=td.description,
                    timeout_seconds=td.timeout_seconds,
                )
            )
        stats_map = await self._workflows.get_agent_execution_stats()
        agents: list[AgentDirectoryItem] = []
        for entry in _STATIC_AGENT_CATALOG:
            name = entry["agent_name"]
            st = stats_map.get(name, {})
            agents.append(
                AgentDirectoryItem(
                    agent_name=name,
                    display_name=entry["display_name"],
                    agent_type=entry["agent_type"],
                    description=entry["description"],
                    responsibilities=list(entry["responsibilities"]),
                    allowed_tools=tools_by_agent.get(name, []),
                    runtime_stats=AgentRuntimeStats(
                        total_executions=int(st.get("total_executions", 0)),
                        completed_count=int(st.get("completed_count", 0)),
                        failed_count=int(st.get("failed_count", 0)),
                        awaiting_approval_count=int(st.get("awaiting_approval_count", 0)),
                        last_execution_at=st.get("last_execution_at"),
                    ),
                )
            )
        recent_rows, _ = await self._workflows.list_workflows(limit=10, offset=0)
        return AgentDirectoryResponse(
            agents=agents,
            recent_workflows=[_to_workflow_summary(wf, email) for wf, email in recent_rows],
        )

    async def list_workflows(
        self,
        actor: ActorContext,
        *,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
        agent: str | None = None,
        q: str | None = None,
    ) -> PaginatedResponse[AdminWorkflowSummaryResponse]:
        """List workflow executions for administrators without conversation content."""
        self._require_admin(actor)
        rows, total = await self._workflows.list_workflows(
            limit=limit,
            offset=offset,
            status=status,
            agent=agent,
            q=q,
        )
        return PaginatedResponse[AdminWorkflowSummaryResponse](
            items=[_to_workflow_summary(wf, email) for wf, email in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_workflow_detail(
        self, actor: ActorContext, workflow_id: uuid.UUID
    ) -> AdminWorkflowDetailResponse:
        """Return workflow execution metadata and tool steps for administrators."""
        self._require_admin(actor)
        detail = await self._workflows.get_workflow_detail(workflow_id)
        if detail is None:
            raise NotFoundError("Workflow execution was not found.")
        wf, actor_email, tools = detail
        summary = _to_workflow_summary(wf, actor_email)
        return AdminWorkflowDetailResponse(
            **summary.model_dump(),
            tool_executions=[_to_tool_step(t) for t in tools],
        )

    async def list_audit_logs(
        self,
        actor: ActorContext,
        *,
        limit: int = 20,
        offset: int = 0,
        actor_user_id: uuid.UUID | None = None,
        action: str | None = None,
        category: str | None = None,
        outcome: str | None = None,
        resource_type: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        q: str | None = None,
    ) -> PaginatedResponse[AuditLogItemResponse]:
        """List immutable audit log records with sensitive-key redaction."""
        self._require_admin(actor)
        rows, total = await self._audits.list_audit_logs(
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
        return PaginatedResponse[AuditLogItemResponse](
            items=[_to_audit_item(log, email) for log, email in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def _probe_health(self) -> ServiceDependencyHealth:
        db_status = "ok"
        try:
            await self._session.execute(text("SELECT 1"))
        except Exception:
            db_status = "unavailable"

        redis_status = "unavailable"
        try:
            r = aioredis.from_url(
                self._settings.redis_url,
                socket_connect_timeout=self._settings.redis_timeout_seconds,
                socket_timeout=self._settings.redis_timeout_seconds,
            )
            try:
                await cast(Awaitable[bool], r.ping())
                redis_status = "ok"
            finally:
                await r.aclose()
        except Exception:
            redis_status = "unavailable"

        opa_status = "unavailable"
        try:
            async with httpx.AsyncClient(
                timeout=max(0.5, self._settings.opa_timeout_ms / 1000.0)
            ) as client:
                resp = await client.get(f"{self._settings.opa_url.rstrip('/')}/health")
                if resp.status_code == 200:
                    opa_status = "ok"
        except Exception:
            opa_status = "unavailable"

        ollama_status = "unavailable"
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get(f"{self._settings.ollama_base_url.rstrip('/')}/api/tags")
                if resp.status_code == 200:
                    ollama_status = "ok"
        except Exception:
            ollama_status = "unavailable"

        return ServiceDependencyHealth(
            database=db_status,
            redis=redis_status,
            opa=opa_status,
            ollama=ollama_status,
        )

    async def get_system_settings(self, actor: ActorContext) -> AdminSystemSettingsResponse:
        """Return sanitized non-secret system configuration and dependency health."""
        self._require_admin(actor)
        health = await self._probe_health()
        rows = await self._system_settings.list_settings()
        persisted = [
            EditableSystemSettingItem(
                key=row.key,
                value=_redact_sensitive(row.value)
                if isinstance(row.value, dict)
                else {},
                updated_at=row.updated_at,
            )
            for row in rows
        ]
        return AdminSystemSettingsResponse(
            app_name=self._settings.app_name,
            app_env=self._settings.app_env,
            llm_provider=self._settings.llm_provider,
            llm_model=self._settings.llm_model,
            llm_default_is_mock=self._settings.llm_provider == "mock",
            ollama_base_url=self._settings.ollama_base_url,
            opa_url=self._settings.opa_url,
            opa_timeout_ms=self._settings.opa_timeout_ms,
            opa_fail_closed=True,
            provisioning_worker_enabled=self._settings.provisioning_worker_enabled,
            access_request_ttl_hours=self._settings.access_request_ttl_hours,
            rate_limit_window_seconds=self._settings.rate_limit_window_seconds,
            rate_limit_login_ip_limit=self._settings.rate_limit_login_ip_limit,
            rate_limit_login_email_limit=self._settings.rate_limit_login_email_limit,
            rate_limit_kb_query_limit=self._settings.rate_limit_kb_query_limit,
            rate_limit_assistant_message_limit=self._settings.rate_limit_assistant_message_limit,
            health=health,
            persisted_settings=persisted,
        )

    async def update_system_setting(
        self,
        actor: ActorContext,
        key: str,
        payload: AdminSettingUpdateRequest,
    ) -> EditableSystemSettingItem:
        """Update an allowlisted non-secret operational display setting (admin-only)."""
        self._require_admin(actor)
        normalized_key = key.strip()
        if normalized_key not in _ALLOWED_EDITABLE_SETTING_KEYS:
            raise ValidationError(
                f"Setting '{normalized_key}' is read-only or not permitted for UI updates."
            )
        row = await self._system_settings.upsert(
            key=normalized_key,
            value=payload.value,
            updated_by=actor.user_id,
        )
        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="admin.setting_updated",
            category="admin",
            outcome="success",
            resource_type="system_setting",
            resource_id=normalized_key,
            details={"key": normalized_key},
        )
        await self._session.commit()
        return EditableSystemSettingItem(
            key=row.key,
            value=row.value,
            updated_at=row.updated_at,
        )

"""Strict Pydantic v2 schemas for Administrator governance & monitoring endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import Field, field_validator

from app.schemas.common import StrictRequestModel, StrictResponseModel


class AgentToolMetadata(StrictResponseModel):
    """Static tool allowlist metadata for an AI agent."""

    tool_name: str
    action: str
    resource_type: str
    description: str
    timeout_seconds: float


class AgentRuntimeStats(StrictResponseModel):
    """Measured runtime execution metrics from workflow_executions."""

    total_executions: int
    completed_count: int
    failed_count: int
    awaiting_approval_count: int
    last_execution_at: datetime | None


class AgentDirectoryItem(StrictResponseModel):
    """Read-only agent catalog entry separating static metadata from measured stats."""

    agent_name: str
    display_name: str
    agent_type: str
    description: str
    responsibilities: list[str]
    allowed_tools: list[AgentToolMetadata]
    runtime_stats: AgentRuntimeStats


class AgentDirectoryResponse(StrictResponseModel):
    """Administrator agent monitoring response."""

    agents: list[AgentDirectoryItem]
    recent_workflows: list[AdminWorkflowSummaryResponse]


class AdminToolExecutionResponse(StrictResponseModel):
    """Sanitized tool execution step within a workflow."""

    id: uuid.UUID
    agent_name: str
    tool_name: str
    outcome: str
    latency_ms: float | None
    started_at: datetime
    completed_at: datetime | None
    error_code: str | None


class AdminWorkflowSummaryResponse(StrictResponseModel):
    """Administrator workflow execution list item (never exposes conversation content)."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    actor_user_id: uuid.UUID
    actor_email: str | None
    status: str
    selected_agent: str | None
    error_code: str | None
    started_at: datetime
    completed_at: datetime | None
    duration_ms: float | None


class AdminWorkflowDetailResponse(AdminWorkflowSummaryResponse):
    """Administrator workflow execution detail with tool steps."""

    tool_executions: list[AdminToolExecutionResponse]


class AuditLogItemResponse(StrictResponseModel):
    """Sanitized immutable audit log entry."""

    id: int
    occurred_at: datetime
    actor_type: str
    actor_user_id: uuid.UUID | None
    actor_email: str | None
    actor_agent: str | None
    action: str
    category: str
    resource_type: str | None
    resource_id: str | None
    outcome: str
    request_id: str | None
    workflow_execution_id: uuid.UUID | None
    ip_address: str | None
    details: dict[str, Any] | None


class ServiceDependencyHealth(StrictResponseModel):
    """Live dependency availability status."""

    database: str
    redis: str
    opa: str
    ollama: str


class EditableSystemSettingItem(StrictResponseModel):
    """Safe persisted non-secret system setting."""

    key: str
    value: dict[str, Any]
    updated_at: datetime | None


class AdminSystemSettingsResponse(StrictResponseModel):
    """Sanitized system configuration & health overview (zero secrets)."""

    app_name: str
    app_env: str
    llm_provider: str
    llm_model: str
    llm_default_is_mock: bool
    ollama_base_url: str
    opa_url: str
    opa_timeout_ms: int
    opa_fail_closed: bool
    provisioning_worker_enabled: bool
    access_request_ttl_hours: int
    rate_limit_window_seconds: int
    rate_limit_login_ip_limit: int
    rate_limit_login_email_limit: int
    rate_limit_kb_query_limit: int
    rate_limit_assistant_message_limit: int
    health: ServiceDependencyHealth
    persisted_settings: list[EditableSystemSettingItem]


class AdminSettingUpdateRequest(StrictRequestModel):
    """Allowlisted non-secret setting update payload."""

    value: dict[str, Any] = Field(min_length=1)

    @field_validator("value")
    @classmethod
    def _validate_size(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(value) > 10:
            raise ValueError("Setting payload must contain at most 10 keys.")
        return value

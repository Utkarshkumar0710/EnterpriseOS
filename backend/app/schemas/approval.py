"""Pydantic v2 schemas for Human-in-the-Loop approvals and access grants."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import Field, field_validator

from app.schemas.common import StrictRequestModel, StrictResponseModel


class ApprovalDecisionChoice(StrEnum):
    """Allowed human approval decision values."""

    APPROVED = "approved"
    REJECTED = "rejected"


class ApprovalDecisionCreateRequest(StrictRequestModel):
    """Request payload for approving or rejecting an assigned approval task."""

    decision: ApprovalDecisionChoice
    reason: str = Field(min_length=3, max_length=2000)
    idempotency_key: str = Field(min_length=8, max_length=128)

    @field_validator("reason", "idempotency_key")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class ApprovalDecisionResponse(StrictResponseModel):
    """Serialized immutable approval decision."""

    id: uuid.UUID
    approval_request_id: uuid.UUID
    actor_user_id: uuid.UUID
    decision: str
    reason: str
    parameter_hash: str
    idempotency_key: str
    created_at: datetime


class AccessGrantResponse(StrictResponseModel):
    """Serialized mock or external access grant."""

    id: uuid.UUID
    access_request_id: uuid.UUID
    approval_decision_id: uuid.UUID
    user_id: uuid.UUID
    resource_identifier: str
    access_level: str
    status: str
    external_grant_id: str | None = None
    is_mock: bool = True
    granted_at: datetime
    expires_at: datetime | None = None


class ApprovalRequestSummaryResponse(StrictResponseModel):
    """Summary of an assigned approval task."""

    id: uuid.UUID
    access_request_id: uuid.UUID
    requester_user_id: uuid.UUID
    requester_name: str
    requester_email: str
    resource_identifier: str
    requested_access_level: str
    assigned_approver_id: uuid.UUID
    approver_strategy: str
    status: str
    access_request_status: str
    expires_at: datetime
    decided_at: datetime | None = None
    created_at: datetime


class ApprovalRequestDetailResponse(ApprovalRequestSummaryResponse):
    """Detailed approval task with canonical hash, decision, and grant."""

    business_justification: str
    parameter_hash: str
    workflow_execution_id: uuid.UUID | None = None
    decision: ApprovalDecisionResponse | None = None
    grant: AccessGrantResponse | None = None


class ApprovalDecisionResultResponse(StrictResponseModel):
    """Response returned after recording an approval decision and optional execution."""

    approval_request: ApprovalRequestDetailResponse
    replayed: bool = False

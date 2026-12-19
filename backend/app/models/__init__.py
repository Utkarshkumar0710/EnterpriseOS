"""SQLAlchemy ORM models."""

from app.models.audit import AuditLog
from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.identity import (
    Department,
    Permission,
    Role,
    RolePermission,
    Team,
    User,
    UserDepartment,
    UserRole,
    UserSession,
)
from app.models.knowledge import CompanyPolicy, Document, DocumentChunk, DocumentPermission
from app.models.notifications import Notification
from app.models.settings import SystemSetting
from app.models.tickets import SupportTicket, TicketComment, TicketEvent
from app.models.workflows import (
    AccessGrant,
    AccessProvisioningOutbox,
    AccessRequest,
    ApprovalDecision,
    ApprovalRequest,
    Conversation,
    Message,
    ToolExecution,
    WorkflowExecution,
)

__all__ = [
    "AccessGrant",
    "AccessProvisioningOutbox",
    "AccessRequest",
    "ApprovalDecision",
    "ApprovalRequest",
    "AuditLog",
    "Base",
    "CompanyPolicy",
    "Conversation",
    "Department",
    "Document",
    "DocumentChunk",
    "DocumentPermission",
    "Message",
    "Notification",
    "Permission",
    "Role",
    "RolePermission",
    "SupportTicket",
    "SystemSetting",
    "Team",
    "TicketComment",
    "TicketEvent",
    "TimestampMixin",
    "ToolExecution",
    "UUIDPrimaryKeyMixin",
    "User",
    "UserDepartment",
    "UserRole",
    "UserSession",
    "WorkflowExecution",
]

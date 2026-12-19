"""Data-access repositories (SQLAlchemy async queries only)."""

from app.repositories.approval_repository import ApprovalRepository
from app.repositories.knowledge_repository import (
    DocumentRepository,
    KnowledgeChunkRepository,
    KnowledgePrincipalScope,
    PolicyRepository,
)
from app.repositories.notification_repository import NotificationRepository
from app.repositories.outbox_repository import OutboxRepository
from app.repositories.ticket_repository import TicketRepository
from app.repositories.workflow_repository import (
    AccessRequestRepository,
    ConversationRepository,
    WorkflowRepository,
)

__all__ = [
    "AccessRequestRepository",
    "ApprovalRepository",
    "ConversationRepository",
    "DocumentRepository",
    "KnowledgeChunkRepository",
    "KnowledgePrincipalScope",
    "NotificationRepository",
    "OutboxRepository",
    "PolicyRepository",
    "TicketRepository",
    "WorkflowRepository",
]

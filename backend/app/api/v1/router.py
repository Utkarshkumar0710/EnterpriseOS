"""Top-level API v1 router."""

from fastapi import APIRouter

from app.api.v1 import (
    access_requests,
    admin,
    approvals,
    assistant,
    auth,
    departments,
    documents,
    knowledge,
    notifications,
    policies,
    research,
    roles,
    tickets,
    users,
)

api_v1_router = APIRouter()
api_v1_router.include_router(auth.router)
api_v1_router.include_router(users.router)
api_v1_router.include_router(roles.router)
api_v1_router.include_router(departments.router)
api_v1_router.include_router(tickets.router)
api_v1_router.include_router(notifications.router)
api_v1_router.include_router(documents.router)
api_v1_router.include_router(knowledge.router)
api_v1_router.include_router(policies.router)
api_v1_router.include_router(assistant.router)
api_v1_router.include_router(access_requests.router)
api_v1_router.include_router(approvals.router)
api_v1_router.include_router(research.router)
api_v1_router.include_router(admin.router)

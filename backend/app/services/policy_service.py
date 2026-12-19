"""Enterprise CompanyPolicy management service."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.models.knowledge import CompanyPolicy
from app.repositories.knowledge_repository import DocumentRepository, PolicyRepository
from app.schemas.knowledge import (
    PolicyCategory,
    PolicyCreateRequest,
    PolicyListResponse,
    PolicyResponse,
    PolicyUpdateRequest,
)
from app.security.context import ActorContext
from app.services.audit_service import AuditService
from app.services.exceptions import ConflictError, NotFoundError
from app.services.knowledge_authz import KnowledgeAuthorizationService


class PolicyService:
    """Manages enterprise company policies with admin write control and audit logging."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = PolicyRepository(session)
        self._doc_repo = DocumentRepository(session)
        self._authz = KnowledgeAuthorizationService(session)
        self._audit = AuditService(session)

    async def create_policy(
        self,
        actor: ActorContext,
        request: PolicyCreateRequest,
    ) -> PolicyResponse:
        """Create a new CompanyPolicy (active Administrators only)."""
        await self._authz.require_active_admin(actor)

        code = request.code.strip().upper()
        if await self._repo.get_by_code(code) is not None:
            raise ConflictError(f"Policy code '{code}' already exists.")

        if (
            request.document_id is not None
            and await self._doc_repo.get_by_id(request.document_id) is None
        ):
            raise NotFoundError("Linked Knowledge Base document not found.")

        policy = CompanyPolicy(
            id=uuid7(),
            code=code,
            title=request.title.strip(),
            category=request.category.value,
            body=request.body.strip(),
            effective_from=request.effective_from,
            document_id=request.document_id,
            owner_id=actor.user_id,
            updated_by=actor.user_id,
        )
        await self._repo.create_policy(policy)

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="kb.policy.created",
            category="admin",
            outcome="success",
            resource_type="company_policy",
            resource_id=str(policy.id),
            details={"code": policy.code, "category": policy.category, "version": policy.version},
        )
        await self._session.commit()
        await self._session.refresh(policy)
        return PolicyResponse.model_validate(policy)

    async def update_policy(
        self,
        actor: ActorContext,
        policy_id: uuid.UUID,
        request: PolicyUpdateRequest,
    ) -> PolicyResponse:
        """Update an existing CompanyPolicy and increment version on content changes."""
        await self._authz.require_active_admin(actor)
        policy = await self._repo.get_by_id(policy_id)
        if policy is None:
            raise NotFoundError("Policy not found.")

        if (
            request.document_id is not None
            and await self._doc_repo.get_by_id(request.document_id) is None
        ):
            raise NotFoundError("Linked Knowledge Base document not found.")

        content_changed = False
        if request.title is not None and request.title.strip() != policy.title:
            policy.title = request.title.strip()
            content_changed = True
        if request.body is not None and request.body.strip() != policy.body:
            policy.body = request.body.strip()
            content_changed = True
        if request.category is not None:
            policy.category = request.category.value
        if request.is_active is not None:
            policy.is_active = request.is_active
        if request.effective_from is not None:
            policy.effective_from = request.effective_from
        if request.document_id is not None:
            policy.document_id = request.document_id

        if content_changed:
            policy.version += 1
        policy.updated_by = actor.user_id

        await self._audit.log_event(
            actor_user_id=actor.user_id,
            action="kb.policy.updated",
            category="admin",
            outcome="success",
            resource_type="company_policy",
            resource_id=str(policy.id),
            details={
                "code": policy.code,
                "version": policy.version,
                "is_active": policy.is_active,
            },
        )
        await self._session.commit()
        await self._session.refresh(policy)
        return PolicyResponse.model_validate(policy)

    async def list_policies(
        self,
        actor: ActorContext,
        *,
        active_only: bool = True,
        category: PolicyCategory | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PolicyListResponse:
        """List company policies for any active authenticated user."""
        await self._authz.require_active_user(actor.user_id)
        items, total = await self._repo.list_policies(
            active_only=active_only,
            category=category.value if category else None,
            limit=limit,
            offset=offset,
        )
        return PolicyListResponse(
            items=[PolicyResponse.model_validate(p) for p in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_policy(
        self,
        actor: ActorContext,
        policy_id: uuid.UUID,
    ) -> PolicyResponse:
        """Fetch a single company policy for any active authenticated user."""
        await self._authz.require_active_user(actor.user_id)
        policy = await self._repo.get_by_id(policy_id)
        if policy is None:
            raise NotFoundError("Policy not found.")
        return PolicyResponse.model_validate(policy)

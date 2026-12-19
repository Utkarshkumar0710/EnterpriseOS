"""Knowledge Base document management endpoints (/api/v1/documents)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context
from app.core.config import Settings, get_settings
from app.core.database import get_db_session
from app.core.redis import get_redis_client
from app.schemas.knowledge import (
    DocumentAccessLevel,
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentMimeType,
    DocumentPermissionGrant,
    DocumentPermissionsReadResponse,
    DocumentPermissionsUpdateRequest,
    DocumentUploadRequest,
)
from app.security.client_ip import resolve_client_ip
from app.security.context import ActorContext
from app.security.rate_limit import enforce_document_upload_rate_limit
from app.services.document_service import DocumentService
from app.services.exceptions import ValidationError

router = APIRouter(prefix="/documents", tags=["documents"])

ActorDep = Annotated[ActorContext, Depends(get_actor_context)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
RedisDep = Annotated[Redis, Depends(get_redis_client)]

_PERMISSIONS_ADAPTER = TypeAdapter(list[DocumentPermissionGrant])


@router.post(
    "",
    response_model=DocumentDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    request: Request,
    actor: ActorDep,
    session: SessionDep,
    settings: SettingsDep,
    redis_client: RedisDep,
    file: Annotated[UploadFile, File(...)],
    title: Annotated[str, Form(...)],
    access_level: Annotated[DocumentAccessLevel, Form(...)],
    description: Annotated[str | None, Form()] = None,
    department_id: Annotated[uuid.UUID | None, Form()] = None,
    permissions_json: Annotated[str | None, Form()] = None,
    version_group_id: Annotated[uuid.UUID | None, Form()] = None,
) -> DocumentDetailResponse:
    """Upload and ingest a PDF or TXT document into the Knowledge Base (Admin only)."""
    peer_ip = request.client.host if request.client is not None else None
    client_ip = resolve_client_ip(
        peer_ip,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        x_real_ip=request.headers.get("x-real-ip"),
        trusted_proxy_cidrs=settings.trusted_proxy_cidrs,
    )
    await enforce_document_upload_rate_limit(
        redis_client,
        user_id=actor.user_id,
        client_ip=client_ip,
        settings=settings,
    )

    grants: list[DocumentPermissionGrant] = []
    if permissions_json is not None and permissions_json.strip():
        try:
            grants = _PERMISSIONS_ADAPTER.validate_json(permissions_json)
        except (PydanticValidationError, ValueError) as exc:
            raise ValidationError("Invalid permissions_json payload.") from exc

    raw_mime = (file.content_type or "").split(";")[0].strip().lower()
    try:
        mime_enum = DocumentMimeType(raw_mime)
    except ValueError as exc:
        raise ValidationError(
            "Unsupported file MIME type. Allowed: application/pdf, text/plain."
        ) from exc

    max_bytes = settings.knowledge_max_upload_bytes
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise ValidationError(
            f"Uploaded file exceeds maximum allowed size of {max_bytes} bytes."
        )

    try:
        upload_request = DocumentUploadRequest(
            title=title,
            description=description,
            file_name=file.filename or "document",
            mime_type=mime_enum,
            access_level=access_level,
            department_id=department_id,
            permissions=grants,
            version_group_id=version_group_id,
        )
    except (PydanticValidationError, ValueError) as exc:
        raise ValidationError(str(exc)) from exc

    return await DocumentService(session, settings=settings).upload_and_ingest(
        actor,
        upload_request,
        content,
    )


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    actor: ActorDep,
    session: SessionDep,
    settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    access_level: DocumentAccessLevel | None = None,
    department_id: uuid.UUID | None = None,
    include_archived: bool = False,
) -> DocumentListResponse:
    """List documents authorized for the actor (or all metadata for Admins)."""
    return await DocumentService(session, settings=settings).list_documents(
        actor,
        access_level=access_level,
        department_id=department_id,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )


@router.get("/{document_id}", response_model=DocumentDetailResponse)
async def get_document(
    document_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
    settings: SettingsDep,
) -> DocumentDetailResponse:
    """Fetch authorized document metadata (returns 404 if missing or unauthorized)."""
    return await DocumentService(session, settings=settings).get_document(
        actor,
        document_id,
    )


@router.get("/{document_id}/permissions", response_model=DocumentPermissionsReadResponse)
async def get_document_permissions(
    document_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
    settings: SettingsDep,
) -> DocumentPermissionsReadResponse:
    """Fetch document permission grants only (Admin only; never exposes content)."""
    return await DocumentService(session, settings=settings).get_document_permissions(
        actor,
        document_id,
    )


@router.put("/{document_id}/permissions", response_model=DocumentDetailResponse)
async def update_document_permissions(
    document_id: uuid.UUID,
    payload: DocumentPermissionsUpdateRequest,
    actor: ActorDep,
    session: SessionDep,
    settings: SettingsDep,
) -> DocumentDetailResponse:
    """Replace explicit document permissions and/or access level (Admin only)."""
    return await DocumentService(session, settings=settings).update_permissions(
        actor,
        document_id,
        payload,
    )


@router.post("/{document_id}/archive", response_model=DocumentDetailResponse)
async def archive_document(
    document_id: uuid.UUID,
    actor: ActorDep,
    session: SessionDep,
    settings: SettingsDep,
) -> DocumentDetailResponse:
    """Archive a Knowledge Base document (Admin only)."""
    return await DocumentService(session, settings=settings).archive_document(
        actor,
        document_id,
    )

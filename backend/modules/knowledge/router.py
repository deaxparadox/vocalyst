"""HTTP API for Company Knowledge management."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from common.security.authorization import requires
from common.security.roles import Role
from database.dependencies import get_db
from modules.auth.tenant import get_current_tenant
from modules.knowledge.api_schema import (
    CreateWebsiteSourceInput,
    KnowledgeJobResponse,
    KnowledgeSourceListResponse,
)
from modules.knowledge.exceptions import KnowledgeError
from modules.knowledge.service import KnowledgeAPIService
from modules.knowledge.storage import read_upload_with_limit

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


def _org_id(tenant: dict) -> uuid.UUID:
    return uuid.UUID(str(tenant["organization_id"]))


def _user_id(tenant: dict) -> uuid.UUID | None:
    uid = tenant.get("user_id")
    return uuid.UUID(str(uid)) if uid else None


def _to_http(exc: KnowledgeError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/sources", response_model=KnowledgeSourceListResponse)
def list_knowledge_sources(
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    return KnowledgeAPIService.list_sources(db, _org_id(tenant))


@router.post(
    "/websites",
    response_model=KnowledgeJobResponse,
    status_code=201,
)
def create_website_source(
    data: CreateWebsiteSourceInput,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    try:
        result = KnowledgeAPIService.create_website_source(
            db,
            _org_id(tenant),
            _user_id(tenant),
            data,
        )
        db.commit()
        return result
    except KnowledgeError as exc:
        db.rollback()
        raise _to_http(exc) from exc


@router.post(
    "/files",
    response_model=KnowledgeJobResponse,
    status_code=201,
)
async def create_file_source(
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    description: str | None = Form(default=None),
    title: str | None = Form(default=None),
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    filename = (file.filename or "").strip()
    if not filename:
        from modules.knowledge.exceptions import KnowledgeValidationError

        raise _to_http(KnowledgeValidationError("file filename is required"))

    try:
        file_bytes = await read_upload_with_limit(file)
        result = await KnowledgeAPIService.create_file_source(
            db,
            _org_id(tenant),
            _user_id(tenant),
            file_bytes=file_bytes,
            filename=filename,
            content_type=file.content_type,
            name=(name or "").strip() or None,
            description=(description or "").strip() or None,
            title=(title or "").strip() or None,
        )
        db.commit()
        return result
    except KnowledgeError as exc:
        db.rollback()
        raise _to_http(exc) from exc
    except Exception:
        db.rollback()
        raise


@router.delete("/{source_id}", status_code=204)
async def delete_knowledge_source(
    source_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    try:
        await KnowledgeAPIService.delete_source(db, _org_id(tenant), source_id)
        db.commit()
    except KnowledgeError as exc:
        db.rollback()
        raise _to_http(exc) from exc
    except Exception:
        db.rollback()
        raise


@router.post(
    "/{source_id}/reprocess",
    response_model=KnowledgeJobResponse,
)
async def reprocess_knowledge_source(
    source_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    try:
        result = await KnowledgeAPIService.reprocess_source(
            db, _org_id(tenant), source_id
        )
        db.commit()
        return result
    except KnowledgeError as exc:
        db.rollback()
        raise _to_http(exc) from exc
    except Exception:
        db.rollback()
        raise

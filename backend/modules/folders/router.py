"""HTTP API for folder management."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from common.security.authorization import requires
from common.security.roles import Role
from database.dependencies import get_db
from modules.auth.tenant import get_current_tenant
from modules.folders.schema import (
    AddFolderMemberInput,
    CreateFolderInput,
    DeleteFolderResponse,
    FolderContentsResponse,
    FolderListResponse,
    FolderMembersResponse,
    FolderOut,
    UpdateFolderInput,
)
from modules.folders.service import FolderService

router = APIRouter(prefix="/folders", tags=["folders"])


def _org_id(tenant: dict) -> uuid.UUID:
    return uuid.UUID(str(tenant["organization_id"]))


def _user_id(tenant: dict) -> uuid.UUID | None:
    uid = tenant.get("user_id")
    return uuid.UUID(str(uid)) if uid else None


@router.get("", response_model=FolderListResponse)
def list_folders(
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    return FolderListResponse(folders=FolderService.list_folders(db, tenant))


@router.post("", response_model=FolderOut, status_code=201)
def create_folder(
    data: CreateFolderInput,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    folder = FolderService.create_folder(
        db, _org_id(tenant), _user_id(tenant), data
    )
    return FolderOut.model_validate(folder)


@router.get("/{folder_id}", response_model=FolderOut)
def get_folder(
    folder_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    folder = FolderService.get_folder(db, _org_id(tenant), folder_id)
    return FolderOut.model_validate(folder)


@router.patch("/{folder_id}", response_model=FolderOut)
def update_folder(
    folder_id: uuid.UUID,
    data: UpdateFolderInput,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    folder = FolderService.update_folder(db, _org_id(tenant), folder_id, data)
    return FolderOut.model_validate(folder)


@router.delete("/{folder_id}", response_model=DeleteFolderResponse)
def delete_folder(
    folder_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN, Role.AGENT)),
):
    return FolderService.delete_folder(db, _org_id(tenant), folder_id)


@router.get("/{folder_id}/contents", response_model=FolderContentsResponse)
def get_folder_contents(
    folder_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(get_current_tenant),
):
    return FolderService.get_contents(db, _org_id(tenant), folder_id)


@router.get("/{folder_id}/members", response_model=FolderMembersResponse)
def list_folder_members(
    folder_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    return FolderMembersResponse(
        members=FolderService.list_members(db, _org_id(tenant), folder_id)
    )


@router.post("/{folder_id}/members", status_code=204)
def add_folder_member(
    folder_id: uuid.UUID,
    data: AddFolderMemberInput,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    FolderService.add_member(db, _org_id(tenant), folder_id, data.user_id)


@router.delete("/{folder_id}/members/{user_id}", status_code=204)
def remove_folder_member(
    folder_id: uuid.UUID,
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    tenant=Depends(requires(Role.OWNER, Role.ADMIN)),
):
    FolderService.remove_member(db, _org_id(tenant), folder_id, user_id)

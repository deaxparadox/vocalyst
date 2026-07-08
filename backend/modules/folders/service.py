"""Business logic for the folders module.

Visibility rule (see docs/specs/lead-list-campaign-folders-spec.md §3/§7):
OWNER/ADMIN see every folder — and every lead list/campaign/playbook,
filed or not — in the org. AGENT/MEMBER only see folders they're a member
of, but Unfiled items (``folder_id IS NULL``) stay visible to everyone
regardless of role, so nothing disappears for anyone the moment this
feature ships.
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from common.security.roles import Role
from modules.folders.model import Folder
from modules.folders.repository import (
    FolderContentsRepository,
    FolderMemberRepository,
    FolderRepository,
)
from modules.folders.schema import (
    CreateFolderInput,
    DeleteFolderResponse,
    FolderContentsResponse,
    FolderItemSummary,
    FolderMemberOut,
    FolderOut,
    FolderTranscriptSummary,
    UpdateFolderInput,
)


class FolderService:
    # ------------------------------------------------------------------ #
    # Visibility
    # ------------------------------------------------------------------ #

    @staticmethod
    def resolve_visible_folder_ids(
        db: Session, tenant: dict
    ) -> set[uuid.UUID] | None:
        """``None`` means "no restriction" (OWNER/ADMIN). Otherwise the set
        of folder ids the caller may see (possibly empty)."""
        role = str(tenant.get("role"))
        if role in (Role.OWNER.value, Role.ADMIN.value):
            return None
        user_id = uuid.UUID(str(tenant["user_id"]))
        return FolderMemberRepository.folder_ids_for_user(db, user_id)

    # ------------------------------------------------------------------ #
    # CRUD
    # ------------------------------------------------------------------ #

    @staticmethod
    def list_folders(db: Session, tenant: dict) -> list[FolderOut]:
        org_id = uuid.UUID(str(tenant["organization_id"]))
        visible = FolderService.resolve_visible_folder_ids(db, tenant)
        folders = FolderRepository.list_by_org(db, org_id, folder_ids=visible)
        counts = FolderContentsRepository.counts_by_folder(
            db, [f.id for f in folders]
        )
        out: list[FolderOut] = []
        for f in folders:
            ll, camp, pb, tx = counts.get(f.id, (0, 0, 0, 0))
            out.append(
                FolderOut(
                    id=f.id,
                    organization_id=f.organization_id,
                    name=f.name,
                    description=f.description,
                    lead_list_count=ll,
                    campaign_count=camp,
                    playbook_count=pb,
                    transcript_count=tx,
                    created_at=f.created_at,
                    updated_at=f.updated_at,
                )
            )
        return out

    @staticmethod
    def get_folder(
        db: Session, organization_id: uuid.UUID, folder_id: uuid.UUID
    ) -> Folder:
        folder = FolderRepository.get(db, organization_id, folder_id)
        if folder is None:
            raise HTTPException(404, "Folder not found")
        return folder

    @staticmethod
    def create_folder(
        db: Session,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        data: CreateFolderInput,
    ) -> Folder:
        existing = FolderRepository.get_by_name(db, organization_id, data.name)
        if existing is not None:
            raise HTTPException(409, "A folder with that name already exists")

        folder = Folder(
            organization_id=organization_id,
            name=data.name.strip(),
            description=data.description,
            created_by=user_id,
        )
        try:
            FolderRepository.create(db, folder)
            # The creator gets access to the folder they just made — without
            # this an AGENT could create a client folder and then immediately
            # lose the ability to see it.
            if user_id is not None:
                FolderMemberRepository.add(db, folder.id, user_id)
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "A folder with that name already exists")

        db.refresh(folder)
        return folder

    @staticmethod
    def update_folder(
        db: Session,
        organization_id: uuid.UUID,
        folder_id: uuid.UUID,
        data: UpdateFolderInput,
    ) -> Folder:
        folder = FolderRepository.get(db, organization_id, folder_id)
        if folder is None:
            raise HTTPException(404, "Folder not found")

        if data.name is not None and data.name.strip() != folder.name:
            clash = FolderRepository.get_by_name(
                db, organization_id, data.name
            )
            if clash is not None and clash.id != folder.id:
                raise HTTPException(
                    409, "A folder with that name already exists"
                )

        try:
            FolderRepository.update(
                db, folder, name=data.name, description=data.description
            )
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "A folder with that name already exists")

        db.refresh(folder)
        return folder

    @staticmethod
    def delete_folder(
        db: Session, organization_id: uuid.UUID, folder_id: uuid.UUID
    ) -> DeleteFolderResponse:
        folder = FolderRepository.get(db, organization_id, folder_id)
        if folder is None:
            raise HTTPException(404, "Folder not found")

        ll, camp, pb, _tx = FolderContentsRepository.counts_by_folder(
            db, [folder.id]
        ).get(folder.id, (0, 0, 0, 0))

        # Contents are un-filed, never deleted: the folder_id columns on
        # lead_lists/campaigns/playbooks are ondelete=SET NULL, so the DB
        # itself nulls them out the moment this row is deleted. Transcripts
        # need no equivalent write at all — their folder is only ever
        # resolved live through campaigns.folder_id, so once the campaigns
        # above are un-filed, transcripts stop resolving to this folder on
        # their own with no ai_calls row touched.
        FolderRepository.delete(db, folder)
        db.commit()

        return DeleteFolderResponse(
            lead_list_count=ll, campaign_count=camp, playbook_count=pb
        )

    @staticmethod
    def get_contents(
        db: Session, organization_id: uuid.UUID, folder_id: uuid.UUID
    ) -> FolderContentsResponse:
        folder = FolderService.get_folder(db, organization_id, folder_id)
        lead_lists, campaigns, playbooks, calls = FolderContentsRepository.contents(
            db, organization_id, folder_id
        )
        return FolderContentsResponse(
            folder=FolderOut(
                id=folder.id,
                organization_id=folder.organization_id,
                name=folder.name,
                description=folder.description,
                lead_list_count=len(lead_lists),
                campaign_count=len(campaigns),
                playbook_count=len(playbooks),
                transcript_count=len(calls),
                created_at=folder.created_at,
                updated_at=folder.updated_at,
            ),
            lead_lists=[
                FolderItemSummary(id=x.id, name=x.name) for x in lead_lists
            ],
            campaigns=[
                FolderItemSummary(id=x.id, name=x.name) for x in campaigns
            ],
            playbooks=[
                FolderItemSummary(id=x.id, name=x.name) for x in playbooks
            ],
            transcripts=[
                FolderTranscriptSummary(
                    call_id=c.call_id,
                    lead_name=None,
                    campaign_id=c.campaign_id,
                    created_at=c.created_at,
                )
                for c in calls
            ],
        )

    # ------------------------------------------------------------------ #
    # Members
    # ------------------------------------------------------------------ #

    @staticmethod
    def add_member(
        db: Session,
        organization_id: uuid.UUID,
        folder_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        FolderService.get_folder(db, organization_id, folder_id)
        FolderMemberRepository.add(db, folder_id, user_id)
        db.commit()

    @staticmethod
    def remove_member(
        db: Session,
        organization_id: uuid.UUID,
        folder_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        FolderService.get_folder(db, organization_id, folder_id)
        FolderMemberRepository.remove(db, folder_id, user_id)
        db.commit()

    @staticmethod
    def list_members(
        db: Session, organization_id: uuid.UUID, folder_id: uuid.UUID
    ) -> list[FolderMemberOut]:
        from modules.auth.model import User

        FolderService.get_folder(db, organization_id, folder_id)
        user_ids = FolderMemberRepository.list_user_ids(db, folder_id)
        if not user_ids:
            return []
        users = db.query(User).filter(User.id.in_(user_ids)).all()
        return [
            FolderMemberOut(user_id=u.id, email=u.email, full_name=u.full_name)
            for u in users
        ]

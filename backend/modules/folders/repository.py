"""SQLAlchemy access layer for the folders module."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from modules.folders.model import Folder, folder_members


class FolderRepository:
    @staticmethod
    def list_by_org(
        db: Session,
        organization_id: uuid.UUID,
        *,
        folder_ids: set[uuid.UUID] | None = None,
    ) -> list[Folder]:
        """List folders for an org.

        ``folder_ids=None`` means no restriction (OWNER/ADMIN, who bypass
        folder membership). An empty set legitimately means "member of
        nothing" and must still filter to zero rows, so the check is
        ``is not None`` rather than truthiness.
        """
        stmt = select(Folder).where(Folder.organization_id == organization_id)
        if folder_ids is not None:
            stmt = stmt.where(Folder.id.in_(folder_ids))
        stmt = stmt.order_by(Folder.name.asc())
        return list(db.execute(stmt).scalars())

    @staticmethod
    def get(
        db: Session, organization_id: uuid.UUID, folder_id: uuid.UUID
    ) -> Folder | None:
        stmt = select(Folder).where(
            Folder.id == folder_id,
            Folder.organization_id == organization_id,
        )
        return db.execute(stmt).scalar_one_or_none()

    @staticmethod
    def get_by_name(
        db: Session, organization_id: uuid.UUID, name: str
    ) -> Folder | None:
        stmt = select(Folder).where(
            Folder.organization_id == organization_id,
            func.lower(Folder.name) == name.strip().lower(),
        )
        return db.execute(stmt).scalar_one_or_none()

    @staticmethod
    def create(db: Session, folder: Folder) -> Folder:
        db.add(folder)
        db.flush()
        return folder

    @staticmethod
    def update(
        db: Session,
        folder: Folder,
        *,
        name: str | None = None,
        description: str | None = None,
    ) -> Folder:
        if name is not None:
            folder.name = name.strip()
        if description is not None:
            folder.description = description
        db.flush()
        return folder

    @staticmethod
    def delete(db: Session, folder: Folder) -> None:
        db.delete(folder)


class FolderMemberRepository:
    @staticmethod
    def list_user_ids(db: Session, folder_id: uuid.UUID) -> list[uuid.UUID]:
        rows = db.execute(
            select(folder_members.c.user_id).where(
                folder_members.c.folder_id == folder_id
            )
        ).all()
        return [r[0] for r in rows]

    @staticmethod
    def folder_ids_for_user(
        db: Session, user_id: uuid.UUID
    ) -> set[uuid.UUID]:
        rows = db.execute(
            select(folder_members.c.folder_id).where(
                folder_members.c.user_id == user_id
            )
        ).all()
        return {r[0] for r in rows}

    @staticmethod
    def is_member(
        db: Session, folder_id: uuid.UUID, user_id: uuid.UUID
    ) -> bool:
        stmt = select(folder_members.c.folder_id).where(
            folder_members.c.folder_id == folder_id,
            folder_members.c.user_id == user_id,
        )
        return db.execute(stmt).first() is not None

    @staticmethod
    def add(db: Session, folder_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Returns True if added, False if already a member."""
        if FolderMemberRepository.is_member(db, folder_id, user_id):
            return False
        db.execute(
            folder_members.insert().values(
                folder_id=folder_id, user_id=user_id
            )
        )
        db.flush()
        return True

    @staticmethod
    def remove(db: Session, folder_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Returns True if removed, False if not a member."""
        if not FolderMemberRepository.is_member(db, folder_id, user_id):
            return False
        db.execute(
            folder_members.delete().where(
                folder_members.c.folder_id == folder_id,
                folder_members.c.user_id == user_id,
            )
        )
        db.flush()
        return True


class FolderContentsRepository:
    """Cross-module counts/lookups for lead lists, campaigns, playbooks.

    Kept separate from ``FolderRepository`` because it reaches into other
    modules' tables — isolating that coupling to one place.
    """

    @staticmethod
    def counts_by_folder(
        db: Session, folder_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[int, int, int, int]]:
        """Returns {folder_id: (lead_list_count, campaign_count, playbook_count, transcript_count)}."""
        from modules.ai.model import AICall
        from modules.campaign.model import Campaign
        from modules.leads.model import LeadList
        from modules.playbook.model import Playbook

        if not folder_ids:
            return {}

        counts: dict[uuid.UUID, list[int]] = {
            fid: [0, 0, 0, 0] for fid in folder_ids
        }
        for idx, model in enumerate((LeadList, Campaign, Playbook)):
            rows = db.execute(
                select(model.folder_id, func.count())
                .where(model.folder_id.in_(folder_ids))
                .group_by(model.folder_id)
            ).all()
            for folder_id, cnt in rows:
                counts[folder_id][idx] = cnt

        # Transcripts (``AICall`` rows) have no ``folder_id`` of their own —
        # they're only reachable via the campaign that placed them, so this
        # is the one count that requires a join rather than a plain filter.
        transcript_rows = db.execute(
            select(Campaign.folder_id, func.count(AICall.id))
            .join(AICall, AICall.campaign_id == Campaign.id)
            .where(Campaign.folder_id.in_(folder_ids))
            .group_by(Campaign.folder_id)
        ).all()
        for folder_id, cnt in transcript_rows:
            counts[folder_id][3] = cnt

        return {fid: tuple(v) for fid, v in counts.items()}

    @staticmethod
    def contents(
        db: Session, organization_id: uuid.UUID, folder_id: uuid.UUID
    ) -> tuple[list, list, list, list]:
        """Returns (lead_lists, campaigns, playbooks, transcripts) filed in this folder."""
        from modules.ai.model import AICall
        from modules.campaign.model import Campaign
        from modules.leads.model import LeadList
        from modules.playbook.model import Playbook

        lead_lists = list(
            db.execute(
                select(LeadList).where(
                    LeadList.organization_id == organization_id,
                    LeadList.folder_id == folder_id,
                )
            ).scalars()
        )
        campaigns = list(
            db.execute(
                select(Campaign).where(
                    Campaign.organization_id == organization_id,
                    Campaign.folder_id == folder_id,
                )
            ).scalars()
        )
        playbooks = list(
            db.execute(
                select(Playbook).where(
                    Playbook.organization_id == organization_id,
                    Playbook.folder_id == folder_id,
                )
            ).scalars()
        )
        # Transcripts belong to this folder via their campaign, not a direct
        # folder_id — resolve through the campaign ids already fetched above
        # rather than a subquery, and re-check organization_id independently
        # on AICall (belt-and-suspenders tenant isolation, matching the
        # pattern used for lead_lists/campaigns/playbooks above) rather than
        # trusting the campaign_id join alone.
        campaign_ids = [c.id for c in campaigns]
        calls = (
            list(
                db.execute(
                    select(AICall).where(
                        AICall.organization_id == organization_id,
                        AICall.campaign_id.in_(campaign_ids),
                    )
                ).scalars()
            )
            if campaign_ids
            else []
        )
        return lead_lists, campaigns, playbooks, calls

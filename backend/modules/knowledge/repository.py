"""Data-access layer for the Company Knowledge Base module."""

from __future__ import annotations

import uuid
from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from modules.knowledge.model import (
    DOCUMENT_STATUS_PENDING,
    KNOWLEDGE_SOURCE_STATUS_ARCHIVED,
    KnowledgeDocument,
    KnowledgeSource,
)


class KnowledgeSourceRepository:
    @staticmethod
    def create(db: Session, source: KnowledgeSource) -> KnowledgeSource:
        db.add(source)
        db.flush()
        return source

    @staticmethod
    def get(
        db: Session,
        source_id: uuid.UUID,
        *,
        organization_id: uuid.UUID | None = None,
        with_documents: bool = False,
    ) -> KnowledgeSource | None:
        stmt = select(KnowledgeSource).where(KnowledgeSource.id == source_id)
        if organization_id is not None:
            stmt = stmt.where(KnowledgeSource.organization_id == organization_id)
        if with_documents:
            stmt = stmt.options(selectinload(KnowledgeSource.documents))
        return db.execute(stmt).scalar_one_or_none()

    @staticmethod
    def get_by_name(
        db: Session,
        *,
        organization_id: uuid.UUID,
        name: str,
    ) -> KnowledgeSource | None:
        stmt = select(KnowledgeSource).where(
            KnowledgeSource.organization_id == organization_id,
            func.lower(KnowledgeSource.name) == name.strip().lower(),
        )
        return db.execute(stmt).scalar_one_or_none()

    @staticmethod
    def list_for_org(
        db: Session,
        organization_id: uuid.UUID,
        *,
        status: str | None = None,
        include_archived: bool = False,
    ) -> Sequence[KnowledgeSource]:
        stmt = select(KnowledgeSource).where(
            KnowledgeSource.organization_id == organization_id
        )
        if status is not None:
            stmt = stmt.where(KnowledgeSource.status == status)
        elif not include_archived:
            stmt = stmt.where(
                KnowledgeSource.status != KNOWLEDGE_SOURCE_STATUS_ARCHIVED
            )
        stmt = stmt.order_by(KnowledgeSource.updated_at.desc())
        return list(db.execute(stmt).scalars())

    @staticmethod
    def source_ids_for_org(
        db: Session,
        organization_id: uuid.UUID,
    ) -> set[uuid.UUID]:
        stmt = select(KnowledgeSource.id).where(
            KnowledgeSource.organization_id == organization_id
        )
        return set(db.execute(stmt).scalars().all())

    @staticmethod
    def delete(db: Session, source: KnowledgeSource) -> None:
        db.delete(source)
        db.flush()

    @staticmethod
    def set_status(
        db: Session,
        source: KnowledgeSource,
        status: str,
        *,
        error_message: str | None = None,
    ) -> KnowledgeSource:
        source.status = status
        if error_message is not None:
            extra = dict(source.extra_data or {})
            extra["last_error"] = error_message
            source.extra_data = extra
        db.flush()
        return source


class KnowledgeDocumentRepository:
    @staticmethod
    def create(db: Session, document: KnowledgeDocument) -> KnowledgeDocument:
        db.add(document)
        db.flush()
        return document

    @staticmethod
    def get(
        db: Session,
        document_id: uuid.UUID,
        *,
        organization_id: uuid.UUID | None = None,
    ) -> KnowledgeDocument | None:
        stmt = select(KnowledgeDocument).where(KnowledgeDocument.id == document_id)
        if organization_id is not None:
            stmt = stmt.where(
                KnowledgeDocument.organization_id == organization_id
            )
        return db.execute(stmt).scalar_one_or_none()

    @staticmethod
    def list_for_org(
        db: Session,
        organization_id: uuid.UUID,
        *,
        knowledge_source_id: uuid.UUID | None = None,
        status: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> tuple[Sequence[KnowledgeDocument], int]:
        base = select(KnowledgeDocument).where(
            KnowledgeDocument.organization_id == organization_id
        )
        if knowledge_source_id is not None:
            base = base.where(
                KnowledgeDocument.knowledge_source_id == knowledge_source_id
            )
        if status is not None:
            base = base.where(KnowledgeDocument.status == status)

        count_stmt = select(func.count()).select_from(base.subquery())
        total = db.execute(count_stmt).scalar_one()

        rows_stmt = (
            base.order_by(KnowledgeDocument.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = list(db.execute(rows_stmt).scalars())
        return rows, total

    @staticmethod
    def list_for_source(
        db: Session,
        knowledge_source_id: uuid.UUID,
        *,
        organization_id: uuid.UUID,
        status: str | None = None,
    ) -> Sequence[KnowledgeDocument]:
        stmt = select(KnowledgeDocument).where(
            KnowledgeDocument.knowledge_source_id == knowledge_source_id,
            KnowledgeDocument.organization_id == organization_id,
        )
        if status is not None:
            stmt = stmt.where(KnowledgeDocument.status == status)
        stmt = stmt.order_by(KnowledgeDocument.created_at.desc())
        return list(db.execute(stmt).scalars())

    @staticmethod
    def count_for_source(
        db: Session,
        knowledge_source_id: uuid.UUID,
        *,
        organization_id: uuid.UUID,
        status: str | None = None,
    ) -> int:
        stmt = (
            select(func.count())
            .select_from(KnowledgeDocument)
            .where(
                KnowledgeDocument.knowledge_source_id == knowledge_source_id,
                KnowledgeDocument.organization_id == organization_id,
            )
        )
        if status is not None:
            stmt = stmt.where(KnowledgeDocument.status == status)
        return db.execute(stmt).scalar_one()

    @staticmethod
    def count_by_source_for_org(
        db: Session,
        organization_id: uuid.UUID,
    ) -> dict[uuid.UUID, int]:
        stmt = (
            select(
                KnowledgeDocument.knowledge_source_id,
                func.count(),
            )
            .where(KnowledgeDocument.organization_id == organization_id)
            .group_by(KnowledgeDocument.knowledge_source_id)
        )
        return {
            source_id: int(count)
            for source_id, count in db.execute(stmt).all()
        }

    @staticmethod
    def count_pending_for_org(db: Session, organization_id: uuid.UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(KnowledgeDocument)
            .where(
                KnowledgeDocument.organization_id == organization_id,
                KnowledgeDocument.status == DOCUMENT_STATUS_PENDING,
            )
        )
        return db.execute(stmt).scalar_one()

    @staticmethod
    def delete(db: Session, document: KnowledgeDocument) -> None:
        db.delete(document)
        db.flush()

    @staticmethod
    def set_status(
        db: Session,
        document: KnowledgeDocument,
        status: str,
        *,
        error_message: str | None = None,
        processed_at=None,
    ) -> KnowledgeDocument:
        document.status = status
        document.error_message = error_message
        if processed_at is not None:
            document.processed_at = processed_at
        db.flush()
        return document

    @staticmethod
    def get_by_source_url(
        db: Session,
        *,
        organization_id: uuid.UUID,
        knowledge_source_id: uuid.UUID,
        source_url: str,
    ) -> KnowledgeDocument | None:
        stmt = select(KnowledgeDocument).where(
            KnowledgeDocument.organization_id == organization_id,
            KnowledgeDocument.knowledge_source_id == knowledge_source_id,
            KnowledgeDocument.source_url == source_url,
        )
        return db.execute(stmt).scalar_one_or_none()

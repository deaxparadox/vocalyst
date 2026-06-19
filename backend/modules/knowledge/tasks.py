"""Celery tasks for knowledge-base background ingestion."""

from __future__ import annotations

import asyncio
import uuid

from common.logging import get_logger
from database.session import SessionLocal
from modules.campaign.celery_app import celery_app
from modules.knowledge.ingestion_service import KnowledgeIngestionService
from modules.knowledge.model import KNOWLEDGE_SOURCE_STATUS_FAILED
from modules.knowledge.repository import KnowledgeSourceRepository

log = get_logger("knowledge.tasks")

_PUBLIC_FAILURE_MESSAGE = "Ingestion failed. Contact an administrator if this persists."


def _public_failure_message(exc: Exception) -> str:
    return _PUBLIC_FAILURE_MESSAGE


def _run_async(coro):
    return asyncio.run(coro)


def _mark_source_failed(
    *,
    organization_id: uuid.UUID,
    knowledge_source_id: uuid.UUID,
    error_message: str,
) -> None:
    db = SessionLocal()
    try:
        source = KnowledgeSourceRepository.get(
            db,
            knowledge_source_id,
            organization_id=organization_id,
        )
        if source is None:
            return
        KnowledgeSourceRepository.set_status(
            db,
            source,
            KNOWLEDGE_SOURCE_STATUS_FAILED,
            error_message=error_message[:2000],
        )
        db.commit()
    except Exception:
        db.rollback()
        log.exception(
            "knowledge.tasks.mark_failed_error",
            knowledge_source_id=str(knowledge_source_id),
        )
    finally:
        db.close()


@celery_app.task(name="knowledge.process_website")
def process_website(
    knowledge_source_id: str,
    organization_id: str,
    website_url: str | None = None,
    crawl_limit: int | None = None,
) -> dict:
    """Crawl a website, chunk content, embed, and store vectors in Pinecone."""

    org_id = uuid.UUID(organization_id)
    source_id = uuid.UUID(knowledge_source_id)
    service = KnowledgeIngestionService()
    db = SessionLocal()

    try:
        result = _run_async(
            service.run_website_job(
                db,
                organization_id=org_id,
                knowledge_source_id=source_id,
                website_url=website_url,
                crawl_limit=crawl_limit,
            )
        )
        db.commit()
        return {
            "knowledge_source_id": str(result.knowledge_source_id),
            "organization_id": str(result.organization_id),
            "document_count": result.document_count,
            "indexed_chunks": result.indexed_chunks,
            "failed_documents": result.failed_documents,
            "pages_skipped_unchanged": result.pages_skipped_unchanged,
            "pages_reindexed": result.pages_reindexed,
            "skip_rate": result.skip_rate,
            "pages_discovered": result.pages_discovered,
            "pages_selected": result.pages_selected,
            "pages_filtered": result.pages_filtered,
            "status": result.status,
        }
    except Exception as exc:
        db.rollback()
        _mark_source_failed(
            organization_id=org_id,
            knowledge_source_id=source_id,
            error_message=_public_failure_message(exc),
        )
        log.exception(
            "knowledge.tasks.process_website_failed",
            organization_id=organization_id,
            knowledge_source_id=knowledge_source_id,
        )
        raise
    finally:
        db.close()


@celery_app.task(name="knowledge.process_document")
def process_document(
    knowledge_source_id: str,
    organization_id: str,
    storage_key: str | None = None,
    filename: str | None = None,
    title: str | None = None,
    mime_type: str | None = None,
) -> dict:
    """Parse an uploaded file, chunk content, embed, and store vectors."""

    org_id = uuid.UUID(organization_id)
    source_id = uuid.UUID(knowledge_source_id)
    service = KnowledgeIngestionService()
    db = SessionLocal()

    try:
        result = _run_async(
            service.run_document_job(
                db,
                organization_id=org_id,
                knowledge_source_id=source_id,
                storage_key=storage_key,
                filename=filename,
                title=title,
                mime_type=mime_type,
            )
        )
        db.commit()
        return {
            "knowledge_source_id": str(result.knowledge_source_id),
            "organization_id": str(result.organization_id),
            "document_count": result.document_count,
            "indexed_chunks": result.indexed_chunks,
            "failed_documents": result.failed_documents,
            "status": result.status,
        }
    except Exception as exc:
        db.rollback()
        _mark_source_failed(
            organization_id=org_id,
            knowledge_source_id=source_id,
            error_message=_public_failure_message(exc),
        )
        log.exception(
            "knowledge.tasks.process_document_failed",
            organization_id=organization_id,
            knowledge_source_id=knowledge_source_id,
        )
        raise
    finally:
        db.close()

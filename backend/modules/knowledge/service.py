"""HTTP-facing business logic for Company Knowledge APIs."""

from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from common.logging import get_logger
from modules.knowledge.api_sanitize import sanitize_extra_data_for_api
from modules.knowledge.api_schema import (
    CreateWebsiteSourceInput,
    KnowledgeJobResponse,
    KnowledgeSourceListResponse,
    KnowledgeSourceOut,
)
from modules.knowledge.crawler_service import CrawlerService
from modules.knowledge.dependencies import get_pinecone_service
from modules.knowledge.exceptions import (
    CrawlerValidationError,
    KnowledgeConflictError,
    KnowledgeConfigError,
    KnowledgeError,
    KnowledgeNotFoundError,
    KnowledgeValidationError,
    PineconeAPIError,
    PineconeConfigError,
)
from modules.knowledge.model import (
    KNOWLEDGE_SOURCE_STATUS_FAILED,
    KNOWLEDGE_SOURCE_STATUS_PROCESSING,
    KNOWLEDGE_SOURCE_TYPE_UPLOAD,
    KNOWLEDGE_SOURCE_TYPE_URL,
    KnowledgeSource,
)
from modules.knowledge.repository import (
    KnowledgeDocumentRepository,
    KnowledgeSourceRepository,
)
from modules.knowledge.url_validation import validate_public_website_url

log = get_logger("knowledge.api")


class KnowledgeAPIService:
    """Create, list, delete, and reprocess org-scoped knowledge sources."""

    @staticmethod
    def list_sources(
        db: Session,
        organization_id: uuid.UUID,
    ) -> KnowledgeSourceListResponse:
        sources = KnowledgeSourceRepository.list_for_org(db, organization_id)
        document_counts = KnowledgeDocumentRepository.count_by_source_for_org(
            db, organization_id
        )
        return KnowledgeSourceListResponse(
            sources=[
                KnowledgeAPIService._to_out(
                    organization_id,
                    source,
                    document_count=document_counts.get(source.id, 0),
                )
                for source in sources
            ]
        )

    @staticmethod
    def create_website_source(
        db: Session,
        organization_id: uuid.UUID,
        created_by: uuid.UUID | None,
        data: CreateWebsiteSourceInput,
    ) -> KnowledgeJobResponse:
        from modules.knowledge.crawl4ai_service import Crawl4AIService

        crawler = CrawlerService()
        if not crawler.is_configured() and not Crawl4AIService.is_configured():
            raise KnowledgeConfigError(
                "Website ingestion is not configured "
                "(set CRAWL4AI_ENABLED=true, or enable Firecrawl and set FIRECRAWL_API_KEY)"
            )

        try:
            normalized_url = crawler._normalize_url(data.website_url)
        except CrawlerValidationError as exc:
            raise KnowledgeValidationError(exc.message) from exc

        try:
            validate_public_website_url(normalized_url)
        except CrawlerValidationError as exc:
            raise KnowledgeValidationError(exc.message) from exc

        name = (data.name or CrawlerService._default_source_name(normalized_url)).strip()
        if not name:
            raise KnowledgeValidationError("name is required")
        if len(name) > 120:
            raise KnowledgeValidationError("name must be at most 120 characters")

        KnowledgeAPIService._ensure_unique_name(db, organization_id, name)

        extra_data: dict[str, object] = {"root_url": normalized_url}
        if data.crawl_limit is not None:
            extra_data["crawl_limit"] = data.crawl_limit

        source = KnowledgeSource(
            organization_id=organization_id,
            created_by=created_by,
            name=name,
            description=data.description,
            source_type=KNOWLEDGE_SOURCE_TYPE_URL,
            status=KNOWLEDGE_SOURCE_STATUS_PROCESSING,
            extra_data=extra_data,
        )
        try:
            KnowledgeSourceRepository.create(db, source)
        except IntegrityError as exc:
            raise KnowledgeConflictError(
                f"A knowledge source named '{name}' already exists"
            ) from exc

        from modules.knowledge.tasks import process_website

        task = process_website.delay(
            str(source.id),
            str(organization_id),
            normalized_url,
            data.crawl_limit,
        )
        return KnowledgeJobResponse(
            source=KnowledgeAPIService._to_out(
                organization_id,
                source,
                document_count=0,
            ),
            task_id=task.id,
        )

    @staticmethod
    async def create_file_source(
        db: Session,
        organization_id: uuid.UUID,
        created_by: uuid.UUID | None,
        *,
        file_bytes: bytes,
        filename: str,
        content_type: str | None,
        name: str | None,
        description: str | None,
        title: str | None,
    ) -> KnowledgeJobResponse:
        from modules.knowledge.storage import (
            upload_knowledge_file,
            validate_knowledge_filename,
        )

        safe_filename = validate_knowledge_filename(filename)
        display_name = (name or Path(safe_filename).stem).strip()
        if not display_name:
            raise KnowledgeValidationError("name is required")
        if len(display_name) > 120:
            raise KnowledgeValidationError("name must be at most 120 characters")

        KnowledgeAPIService._ensure_unique_name(db, organization_id, display_name)

        source = KnowledgeSource(
            organization_id=organization_id,
            created_by=created_by,
            name=display_name,
            description=description,
            source_type=KNOWLEDGE_SOURCE_TYPE_UPLOAD,
            status=KNOWLEDGE_SOURCE_STATUS_PROCESSING,
            extra_data={},
        )
        try:
            KnowledgeSourceRepository.create(db, source)
        except IntegrityError as exc:
            raise KnowledgeConflictError(
                f"A knowledge source named '{display_name}' already exists"
            ) from exc

        mime = (content_type or "").strip() or None
        storage_key, extracted_text = await upload_knowledge_file(
            organization_id=organization_id,
            source_id=source.id,
            filename=safe_filename,
            data=file_bytes,
            content_type=mime,
        )
        doc_title = (title or display_name).strip()[:255]
        source.extra_data = {
            "storage_key": storage_key,
            "filename": Path(safe_filename).name,
            "mime_type": mime or "",
            "title": doc_title,
            "text": extracted_text,
        }
        db.flush()

        from modules.knowledge.tasks import process_document

        task = process_document.delay(
            str(source.id),
            str(organization_id),
            storage_key,
            Path(safe_filename).name,
            doc_title,
            mime,
        )
        return KnowledgeJobResponse(
            source=KnowledgeAPIService._to_out(
                organization_id,
                source,
                document_count=0,
            ),
            task_id=task.id,
        )

    @staticmethod
    async def delete_source(
        db: Session,
        organization_id: uuid.UUID,
        source_id: uuid.UUID,
    ) -> None:
        source = KnowledgeAPIService._get_source_or_404(
            db, organization_id, source_id
        )

        await KnowledgeAPIService._delete_vectors_best_effort(
            organization_id, source_id
        )
        await KnowledgeAPIService._delete_storage_best_effort(source)
        KnowledgeSourceRepository.delete(db, source)

    @staticmethod
    async def reprocess_source(
        db: Session,
        organization_id: uuid.UUID,
        source_id: uuid.UUID,
    ) -> KnowledgeJobResponse:
        source = KnowledgeAPIService._get_source_or_404(
            db, organization_id, source_id
        )

        await KnowledgeAPIService._delete_vectors_best_effort(
            organization_id, source.id
        )
        KnowledgeAPIService._delete_documents_for_source(
            db, organization_id, source.id
        )

        extra = dict(source.extra_data or {})
        extra.pop("last_error", None)
        source.extra_data = extra

        KnowledgeSourceRepository.set_status(
            db, source, KNOWLEDGE_SOURCE_STATUS_PROCESSING
        )

        if source.source_type == KNOWLEDGE_SOURCE_TYPE_URL:
            root_url = extra.get("root_url")
            if not root_url:
                raise KnowledgeValidationError(
                    "Website source is missing root_url metadata"
                )
            crawl_limit = extra.get("crawl_limit")
            if crawl_limit is not None:
                try:
                    limit = int(crawl_limit)
                except (TypeError, ValueError) as exc:
                    raise KnowledgeValidationError(
                        "crawl_limit must be an integer"
                    ) from exc
            else:
                limit = None
            from modules.knowledge.tasks import process_website

            task = process_website.delay(
                str(source.id),
                str(organization_id),
                str(root_url),
                limit,
            )
        elif source.source_type == KNOWLEDGE_SOURCE_TYPE_UPLOAD:
            storage_key = extra.get("storage_key")
            if not storage_key:
                raise KnowledgeValidationError(
                    "Upload source is missing storage_key metadata"
                )
            from modules.knowledge.tasks import process_document

            task = process_document.delay(
                str(source.id),
                str(organization_id),
                str(storage_key),
                extra.get("filename"),
                extra.get("title"),
                extra.get("mime_type") or None,
            )
        else:
            raise KnowledgeValidationError(
                f"Source type '{source.source_type}' cannot be reprocessed"
            )

        return KnowledgeJobResponse(
            source=KnowledgeAPIService._to_out(
                organization_id,
                source,
                document_count=0,
            ),
            task_id=task.id,
        )

    @staticmethod
    def _get_source_or_404(
        db: Session,
        organization_id: uuid.UUID,
        source_id: uuid.UUID,
    ) -> KnowledgeSource:
        source = KnowledgeSourceRepository.get(
            db, source_id, organization_id=organization_id
        )
        if source is None:
            raise KnowledgeNotFoundError()
        return source

    @staticmethod
    def _ensure_unique_name(
        db: Session,
        organization_id: uuid.UUID,
        name: str,
    ) -> None:
        existing = KnowledgeSourceRepository.get_by_name(
            db, organization_id=organization_id, name=name
        )
        if existing is not None:
            raise KnowledgeConflictError(
                f"A knowledge source named '{name}' already exists"
            )

    @staticmethod
    def _to_out(
        organization_id: uuid.UUID,
        source: KnowledgeSource,
        *,
        document_count: int | None = None,
    ) -> KnowledgeSourceOut:
        return KnowledgeSourceOut(
            id=source.id,
            organization_id=source.organization_id,
            name=source.name,
            description=source.description,
            source_type=source.source_type,
            status=source.status,
            extra_data=sanitize_extra_data_for_api(source.extra_data),
            document_count=document_count if document_count is not None else 0,
            error_message=(
                "Ingestion failed"
                if source.status == KNOWLEDGE_SOURCE_STATUS_FAILED
                else None
            ),
            created_at=source.created_at,
            updated_at=source.updated_at,
        )

    @staticmethod
    def _delete_documents_for_source(
        db: Session,
        organization_id: uuid.UUID,
        source_id: uuid.UUID,
    ) -> None:
        documents = KnowledgeDocumentRepository.list_for_source(
            db,
            source_id,
            organization_id=organization_id,
        )
        for document in documents:
            KnowledgeDocumentRepository.delete(db, document)

    @staticmethod
    async def _delete_storage_best_effort(source: KnowledgeSource) -> None:
        if source.source_type != KNOWLEDGE_SOURCE_TYPE_UPLOAD:
            return
        storage_key = (source.extra_data or {}).get("storage_key")
        if not storage_key:
            return
        from modules.knowledge.storage import delete_knowledge_file

        await delete_knowledge_file(str(storage_key))

    @staticmethod
    async def _delete_vectors_best_effort(
        organization_id: uuid.UUID,
        source_id: uuid.UUID,
    ) -> None:
        pinecone = get_pinecone_service()
        if not pinecone.is_configured():
            log.warning(
                "knowledge.api.delete_vectors_skipped",
                organization_id=str(organization_id),
                knowledge_source_id=str(source_id),
                reason="pinecone_not_configured",
            )
            return
        try:
            await pinecone.delete_by_source(organization_id, source_id)
        except PineconeConfigError:
            log.warning(
                "knowledge.api.delete_vectors_skipped",
                organization_id=str(organization_id),
                knowledge_source_id=str(source_id),
                reason="pinecone_not_configured",
            )
        except PineconeAPIError as exc:
            log.warning(
                "knowledge.api.delete_vectors_failed",
                organization_id=str(organization_id),
                knowledge_source_id=str(source_id),
                error=str(exc),
            )
        except Exception:
            log.exception(
                "knowledge.api.delete_vectors_failed",
                organization_id=str(organization_id),
                knowledge_source_id=str(source_id),
            )

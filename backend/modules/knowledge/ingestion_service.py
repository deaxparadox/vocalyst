"""Background ingestion orchestration for website and document sources."""

from __future__ import annotations

import asyncio
import hashlib
import time
import uuid

from sqlalchemy.orm import Session

from common.logging import get_logger
from database.session import SessionLocal
from config.settings import settings
from modules.knowledge.crawler_service import CrawlerService
from modules.knowledge.crawl4ai_service import Crawl4AIService
from modules.knowledge.exceptions import CrawlerValidationError, ParserParseError
from modules.knowledge.model import (
    DOCUMENT_SOURCE_TYPE_UPLOAD,
    DOCUMENT_STATUS_PENDING,
    KNOWLEDGE_SOURCE_STATUS_COMPLETED,
    KNOWLEDGE_SOURCE_STATUS_FAILED,
    KNOWLEDGE_SOURCE_STATUS_PROCESSING,
    KnowledgeDocument,
    KnowledgeSource,
)
from modules.knowledge.page_scoring_service import PageScoringService
from modules.knowledge.processor_service import KnowledgeProcessorService
from modules.knowledge.repository import (
    KnowledgeDocumentRepository,
    KnowledgeSourceRepository,
)
from modules.knowledge.schema import SourceJobResult, UrlSelectionResult

log = get_logger("knowledge.ingestion")


class KnowledgeIngestionService:
    """Run full website and document ingestion pipelines."""

    def __init__(
        self,
        *,
        crawler: CrawlerService | None = None,
        crawl4ai: Crawl4AIService | None = None,
        processor: KnowledgeProcessorService | None = None,
        page_scorer: PageScoringService | None = None,
    ) -> None:
        self._crawler = crawler or CrawlerService()
        self._crawl4ai = crawl4ai
        self._processor = processor or KnowledgeProcessorService()
        self._page_scorer = page_scorer or PageScoringService()

    def _get_crawl4ai(self) -> Crawl4AIService:
        if self._crawl4ai is None:
            self._crawl4ai = Crawl4AIService()
        return self._crawl4ai

    async def run_website_job(
        self,
        db: Session,
        *,
        organization_id: uuid.UUID,
        knowledge_source_id: uuid.UUID,
        website_url: str | None = None,
        crawl_limit: int | None = None,
    ) -> SourceJobResult:
        source = self._load_source(db, organization_id, knowledge_source_id)
        root_url = website_url or self._source_value(source, "root_url")
        if not root_url:
            raise CrawlerValidationError("website_url is required for website ingestion")

        KnowledgeSourceRepository.set_status(
            db, source, KNOWLEDGE_SOURCE_STATUS_PROCESSING
        )
        log.info(
            "knowledge.ingestion.website_start",
            organization_id=str(organization_id),
            knowledge_source_id=str(knowledge_source_id),
            website_url=root_url,
        )

        # ---- Step 1: URL discovery (Crawl4AI or Firecrawl) ----
        page_limit = (
            crawl_limit if crawl_limit is not None
            else settings.FIRECRAWL_DEFAULT_CRAWL_LIMIT
        )
        if settings.CRAWL4AI_ENABLED:
            crawl4ai = self._get_crawl4ai()
            # Tag the source with provider metadata
            extra = dict(source.extra_data or {})
            extra.update({"root_url": root_url, "crawl_limit": page_limit, "provider": "crawl4ai"})
            source.extra_data = extra
            db.flush()
            discovery = await crawl4ai.discover_website_urls(root_url, limit=page_limit)
            self._crawler.set_discovered_urls(source.id, discovery.urls)
            discovery_duration_ms = discovery.duration_ms
            log.info(
                "knowledge.ingestion.crawl4ai_discovery",
                organization_id=str(organization_id),
                knowledge_source_id=str(source.id),
                website_url=root_url,
                total_urls_discovered=discovery.total_urls,
                discovery_duration_ms=discovery_duration_ms,
            )
        else:
            crawl_result = await self._crawler.crawl_website(
                db,
                organization_id=organization_id,
                website_url=root_url,
                knowledge_source_id=source.id,
                created_by=source.created_by,
                limit=crawl_limit,
                document_status=DOCUMENT_STATUS_PENDING,
            )
            discovery_duration_ms = crawl_result.discovery_duration_ms

        # ---- Step 2: URL scoring & selection (shared) ----
        raw_urls = self._crawler.get_discovered_urls(source.id)
        selection = None
        if raw_urls:
            selection_limit = settings.KNOWLEDGE_MAX_INDEXED_PAGES
            if crawl_limit is not None:
                selection_limit = min(selection_limit, crawl_limit)
            selection = self._page_scorer.select_urls(
                raw_urls,
                limit=selection_limit,
            )
            self._crawler.set_discovered_urls(source.id, selection.selected_urls)
            log.info(
                "knowledge.ingestion.url_selection",
                organization_id=str(organization_id),
                knowledge_source_id=str(source.id),
                urls_discovered=selection.discovered_count,
                urls_filtered=selection.filtered_count,
                urls_selected=selection.selected_count,
            )

        selected_urls = self._crawler.get_discovered_urls(source.id)
        if not selected_urls:
            extra = dict(source.extra_data or {})
            if selection is not None:
                extra["discovered_url_count"] = selection.discovered_count
                extra["selected_url_count"] = 0
                extra["filtered_url_count"] = selection.filtered_count
            elif raw_urls:
                extra["discovered_url_count"] = len(raw_urls)
            source.extra_data = extra
            KnowledgeSourceRepository.set_status(
                db,
                source,
                KNOWLEDGE_SOURCE_STATUS_FAILED,
                error_message="No URLs selected for crawling",
            )
            return SourceJobResult(
                knowledge_source_id=source.id,
                organization_id=organization_id,
                document_count=0,
                indexed_chunks=0,
                failed_documents=0,
                status=KNOWLEDGE_SOURCE_STATUS_FAILED,
                pages_discovered=selection.discovered_count if selection is not None else len(raw_urls),
                pages_selected=0,
                pages_filtered=selection.filtered_count if selection is not None else 0,
            )

        # ---- Step 3: Page crawling (Crawl4AI or Firecrawl) ----
        if settings.CRAWL4AI_ENABLED:
            parallel_crawl = await crawl4ai.crawl_pages_parallel(selected_urls)
            document_ids, skipped_count = self._crawler.store_crawled_pages(
                db,
                organization_id=organization_id,
                knowledge_source_id=source.id,
                pages=parallel_crawl.pages,
                created_by=source.created_by,
                document_status=DOCUMENT_STATUS_PENDING,
            )
        else:
            document_ids, skipped_count, parallel_crawl = (
                await self._crawler.crawl_and_store_pages(
                    db,
                    organization_id=organization_id,
                    knowledge_source_id=source.id,
                    page_urls=selected_urls,
                    created_by=source.created_by,
                    document_status=DOCUMENT_STATUS_PENDING,
                )
            )

        extra = dict(source.extra_data or {})
        if selection is not None:
            extra["discovered_url_count"] = selection.discovered_count
            extra["selected_url_count"] = selection.selected_count
            extra["filtered_url_count"] = selection.filtered_count
        extra["discovery_complete"] = True
        extra["successful_pages"] = parallel_crawl.successful_pages
        extra["failed_pages"] = parallel_crawl.failed_pages
        extra["crawl_duration_ms"] = parallel_crawl.crawl_duration_ms
        source.extra_data = extra

        log.info(
            "knowledge.ingestion.parallel_crawl",
            organization_id=str(organization_id),
            knowledge_source_id=str(source.id),
            urls_selected=len(selected_urls),
            successful_pages=parallel_crawl.successful_pages,
            failed_pages=parallel_crawl.failed_pages,
            crawl_duration_ms=parallel_crawl.crawl_duration_ms,
            skipped_count=skipped_count,
            discovery_duration_ms=discovery_duration_ms,
            provider="crawl4ai" if settings.CRAWL4AI_ENABLED else "firecrawl",
        )

        # Commit all crawl state before spawning per-worker sessions.
        # Without this commit, workers cannot see content_unchanged flags written
        # above (READ COMMITTED isolation) and will block indefinitely on the row
        # locks held by this session's unflushed UPDATEs.
        db.flush()
        db.commit()

        return await self._index_source_documents(
            db,
            organization_id=organization_id,
            source=source,
            document_ids=document_ids,
            selection=selection,
        )

    async def run_document_job(
        self,
        db: Session,
        *,
        organization_id: uuid.UUID,
        knowledge_source_id: uuid.UUID,
        storage_key: str | None = None,
        filename: str | None = None,
        title: str | None = None,
        mime_type: str | None = None,
    ) -> SourceJobResult:
        source = self._load_source(db, organization_id, knowledge_source_id)
        upload_meta = self._upload_metadata(
            source,
            storage_key=storage_key,
            filename=filename,
            title=title,
            mime_type=mime_type,
        )

        KnowledgeSourceRepository.set_status(
            db, source, KNOWLEDGE_SOURCE_STATUS_PROCESSING
        )
        log.info(
            "knowledge.ingestion.document_start",
            organization_id=str(organization_id),
            knowledge_source_id=str(knowledge_source_id),
            storage_key=upload_meta["storage_key"],
        )

        document = self._create_upload_document(
            db,
            source=source,
            organization_id=organization_id,
            upload_meta=upload_meta,
        )

        # Commit the document INSERT/UPDATE so worker sessions can see it
        # and are not blocked by this session's row lock.
        db.commit()

        return await self._index_source_documents(
            db,
            organization_id=organization_id,
            source=source,
            document_ids=[document.id],
        )

    async def _index_source_documents(
        self,
        db: Session,
        *,
        organization_id: uuid.UUID,
        source: KnowledgeSource,
        document_ids: list[uuid.UUID],
        selection: UrlSelectionResult | None = None,
    ) -> SourceJobResult:
        if not document_ids:
            KnowledgeSourceRepository.set_status(
                db,
                source,
                KNOWLEDGE_SOURCE_STATUS_FAILED,
                error_message="No documents were created for ingestion",
            )
            return SourceJobResult(
                knowledge_source_id=source.id,
                organization_id=organization_id,
                document_count=0,
                indexed_chunks=0,
                failed_documents=0,
                status=KNOWLEDGE_SOURCE_STATUS_FAILED,
            )

        indexed_chunks = 0
        failed_documents = 0
        worker_count = max(1, settings.KNOWLEDGE_PARALLEL_CRAWL_WORKERS)
        started = time.perf_counter()

        log.info(
            "knowledge.ingestion.parallel_index_start",
            organization_id=str(organization_id),
            knowledge_source_id=str(source.id),
            document_count=len(document_ids),
            workers=worker_count,
        )

        semaphore = asyncio.Semaphore(worker_count)

        async def _index_one(document_id: uuid.UUID) -> tuple[int, bool, bool]:
            async with semaphore:
                worker_db = SessionLocal()
                try:
                    result = await self._processor.index_document(
                        worker_db,
                        organization_id=organization_id,
                        document_id=document_id,
                    )
                    worker_db.commit()
                    return result.chunk_count, False, result.skipped
                except Exception:
                    # processor already flushed DOCUMENT_STATUS_FAILED; commit to preserve it.
                    # Only rollback if the commit itself fails.
                    try:
                        worker_db.commit()
                    except Exception:
                        worker_db.rollback()
                    log.exception(
                        "knowledge.ingestion.document_index_failed",
                        organization_id=str(organization_id),
                        knowledge_source_id=str(source.id),
                        document_id=str(document_id),
                    )
                    return 0, True, False
                finally:
                    worker_db.close()

        outcomes = await asyncio.gather(
            *(_index_one(document_id) for document_id in document_ids)
        )
        pages_skipped_unchanged = 0
        pages_reindexed = 0
        for chunk_count, failed, skipped in outcomes:
            if failed:
                failed_documents += 1
            elif skipped:
                pages_skipped_unchanged += 1
            else:
                indexed_chunks += chunk_count
                pages_reindexed += 1

        index_duration_ms = int((time.perf_counter() - started) * 1000)

        if failed_documents:
            KnowledgeSourceRepository.set_status(
                db,
                source,
                KNOWLEDGE_SOURCE_STATUS_FAILED,
                error_message=f"{failed_documents} document(s) failed to index",
            )
            status = KNOWLEDGE_SOURCE_STATUS_FAILED
        else:
            KnowledgeSourceRepository.set_status(
                db, source, KNOWLEDGE_SOURCE_STATUS_COMPLETED
            )
            status = KNOWLEDGE_SOURCE_STATUS_COMPLETED

        log.info(
            "knowledge.ingestion.complete",
            organization_id=str(organization_id),
            knowledge_source_id=str(source.id),
            document_count=len(document_ids),
            indexed_chunks=indexed_chunks,
            failed_documents=failed_documents,
            pages_skipped_unchanged=pages_skipped_unchanged,
            pages_reindexed=pages_reindexed,
            index_duration_ms=index_duration_ms,
            status=status,
        )
        return SourceJobResult(
            knowledge_source_id=source.id,
            organization_id=organization_id,
            document_count=len(document_ids),
            indexed_chunks=indexed_chunks,
            failed_documents=failed_documents,
            status=status,
            pages_skipped_unchanged=pages_skipped_unchanged,
            pages_reindexed=pages_reindexed,
            pages_discovered=selection.discovered_count if selection is not None else 0,
            pages_selected=selection.selected_count if selection is not None else 0,
            pages_filtered=selection.filtered_count if selection is not None else 0,
        )

    @staticmethod
    def _load_source(
        db: Session,
        organization_id: uuid.UUID,
        knowledge_source_id: uuid.UUID,
    ) -> KnowledgeSource:
        source = KnowledgeSourceRepository.get(
            db,
            knowledge_source_id,
            organization_id=organization_id,
        )
        if source is None:
            raise CrawlerValidationError("Knowledge source not found for tenant")
        return source

    @staticmethod
    def _source_value(source: KnowledgeSource, key: str) -> str | None:
        extra = source.extra_data or {}
        value = extra.get(key)
        return str(value).strip() if value else None

    @staticmethod
    def _upload_metadata(
        source: KnowledgeSource,
        *,
        storage_key: str | None,
        filename: str | None,
        title: str | None,
        mime_type: str | None,
    ) -> dict[str, str]:
        extra = source.extra_data or {}
        resolved_storage_key = (storage_key or extra.get("storage_key") or "").strip()
        resolved_filename = (
            filename or extra.get("filename") or source.name or "document"
        ).strip()
        resolved_title = (title or extra.get("title") or resolved_filename).strip()
        resolved_mime = (mime_type or extra.get("mime_type") or "").strip() or None

        if not resolved_storage_key:
            raise ParserParseError("storage_key is required for document ingestion")

        return {
            "storage_key": resolved_storage_key,
            "filename": resolved_filename,
            "title": resolved_title[:255],
            "mime_type": resolved_mime or "",
            "text": (extra.get("text") or "").strip(),
        }

    @staticmethod
    def _create_upload_document(
        db: Session,
        *,
        source: KnowledgeSource,
        organization_id: uuid.UUID,
        upload_meta: dict[str, str],
    ) -> KnowledgeDocument:
        existing = KnowledgeDocumentRepository.get_by_source_url(
            db,
            organization_id=organization_id,
            knowledge_source_id=source.id,
            source_url=upload_meta["storage_key"],
        )
        cached_text = upload_meta.get("text") or ""

        if existing is not None:
            existing.title = upload_meta["title"]
            existing.filename = upload_meta["filename"]
            existing.mime_type = upload_meta["mime_type"] or None
            existing.storage_key = upload_meta["storage_key"]
            existing.status = DOCUMENT_STATUS_PENDING
            existing.error_message = None
            existing.processed_at = None
            if cached_text:
                existing.extra_data = {**(existing.extra_data or {}), "text": cached_text}
            db.flush()
            return existing

        content_hash = hashlib.sha256(upload_meta["storage_key"].encode("utf-8")).hexdigest()
        document = KnowledgeDocument(
            organization_id=organization_id,
            knowledge_source_id=source.id,
            created_by=source.created_by,
            title=upload_meta["title"],
            filename=upload_meta["filename"],
            source_type=DOCUMENT_SOURCE_TYPE_UPLOAD,
            status=DOCUMENT_STATUS_PENDING,
            storage_key=upload_meta["storage_key"],
            source_url=upload_meta["storage_key"],
            mime_type=upload_meta["mime_type"] or None,
            content_hash=content_hash,
            extra_data={"text": cached_text} if cached_text else None,
        )
        return KnowledgeDocumentRepository.create(db, document)

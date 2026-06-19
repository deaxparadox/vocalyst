"""Website ingestion via Firecrawl for the Company Knowledge Base.

Crawls a company website, extracts clean markdown/text per page, and
persists the content as org-scoped :class:`KnowledgeDocument` rows.
No embedding generation in this phase.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from common.logging import get_logger
from config.settings import settings
from modules.knowledge.exceptions import (
    CrawlerAPIError,
    CrawlerConfigError,
    CrawlerValidationError,
)
from modules.knowledge.model import (
    DOCUMENT_SOURCE_TYPE_URL,
    DOCUMENT_STATUS_PENDING,
    DOCUMENT_STATUS_READY,
    KNOWLEDGE_SOURCE_TYPE_URL,
    KnowledgeDocument,
    KnowledgeSource,
)
from modules.knowledge.repository import (
    KnowledgeDocumentRepository,
    KnowledgeSourceRepository,
)
from modules.knowledge.schema import (
    CrawlIngestResult,
    CrawlPageContent,
    ParallelCrawlResult,
    WebsiteDiscoveryResult,
)
from modules.knowledge.url_validation import validate_public_website_url

log = get_logger("knowledge.crawler")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CrawlerService:
    """Crawl company websites with Firecrawl and store extracted content."""

    def __init__(self, *, firecrawl_client: Any | None = None) -> None:
        self._firecrawl_client = firecrawl_client
        # Pending URLs keyed by knowledge_source_id — populated by map/discovery.
        self._discovered_urls: dict[uuid.UUID, list[str]] = {}

    def get_discovered_urls(self, knowledge_source_id: uuid.UUID) -> list[str]:
        """Return URLs discovered for a source (empty when discovery has not run)."""

        return list(self._discovered_urls.get(knowledge_source_id, []))

    def set_discovered_urls(
        self,
        knowledge_source_id: uuid.UUID,
        urls: list[str],
    ) -> None:
        """Replace in-memory discovered URLs for a source."""

        self._discovered_urls[knowledge_source_id] = list(urls)

    def clear_discovered_urls(self, knowledge_source_id: uuid.UUID) -> None:
        """Drop cached discovery results for a source."""

        self._discovered_urls.pop(knowledge_source_id, None)

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @staticmethod
    def is_configured() -> bool:
        if not settings.FIRECRAWL_ENABLED:
            return False
        return bool((settings.FIRECRAWL_API_KEY or "").strip())

    def _get_client(self) -> Any:
        if self._firecrawl_client is not None:
            return self._firecrawl_client
        if not self.is_configured():
            raise CrawlerConfigError()
        try:
            from firecrawl import Firecrawl
        except ImportError as exc:
            raise CrawlerConfigError("firecrawl-py package is not installed") from exc

        kwargs: dict[str, Any] = {"api_key": settings.FIRECRAWL_API_KEY.strip()}
        api_url = (settings.FIRECRAWL_API_URL or "").strip()
        if api_url:
            kwargs["api_url"] = api_url
        self._firecrawl_client = Firecrawl(**kwargs)
        return self._firecrawl_client

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def crawl_website(
        self,
        db: Session,
        *,
        organization_id: uuid.UUID,
        website_url: str,
        knowledge_source_id: uuid.UUID | None = None,
        source_name: str | None = None,
        created_by: uuid.UUID | None = None,
        limit: int | None = None,
        document_status: str = DOCUMENT_STATUS_READY,
    ) -> CrawlIngestResult:
        """Crawl a website and persist extracted page content.

        Creates a URL-type :class:`KnowledgeSource` when ``knowledge_source_id``
        is not provided. Each crawled page becomes a :class:`KnowledgeDocument`
        with markdown and plain text stored in ``extra_data``.
        """

        normalized_url = self._normalize_url(website_url)
        validate_public_website_url(normalized_url)
        if not self.is_configured():
            raise CrawlerConfigError()

        page_limit = limit if limit is not None else settings.FIRECRAWL_DEFAULT_CRAWL_LIMIT

        log.info(
            "knowledge.crawler.crawl_start",
            organization_id=str(organization_id),
            website_url=normalized_url,
            limit=page_limit,
        )

        source = self._resolve_knowledge_source(
            db,
            organization_id=organization_id,
            website_url=normalized_url,
            knowledge_source_id=knowledge_source_id,
            source_name=source_name,
            created_by=created_by,
            page_limit=page_limit,
        )

        discovery = await self.discover_website_urls(
            normalized_url,
            limit=page_limit,
        )
        self._discovered_urls[source.id] = list(discovery.urls)

        log.info(
            "knowledge.crawler.discovery_stored",
            organization_id=str(organization_id),
            knowledge_source_id=str(source.id),
            website_url=normalized_url,
            total_urls_discovered=discovery.total_urls,
            discovery_duration_ms=discovery.duration_ms,
        )

        return CrawlIngestResult(
            knowledge_source_id=source.id,
            website_url=normalized_url,
            page_count=0,
            document_ids=[],
            skipped_count=0,
            discovered_url_count=discovery.total_urls,
            discovery_duration_ms=discovery.duration_ms,
        )

    async def discover_website_urls(
        self,
        website_url: str,
        *,
        limit: int | None = None,
    ) -> WebsiteDiscoveryResult:
        """Discover website URLs via Firecrawl map without crawling content."""

        normalized_url = self._normalize_url(website_url)
        validate_public_website_url(normalized_url)
        if not self.is_configured():
            raise CrawlerConfigError()

        page_limit = limit if limit is not None else settings.FIRECRAWL_DEFAULT_CRAWL_LIMIT
        started = time.perf_counter()

        log.info(
            "knowledge.crawler.discovery_start",
            website_url=normalized_url,
            limit=page_limit,
        )

        urls = await self._map_with_firecrawl(normalized_url, page_limit)
        duration_ms = int((time.perf_counter() - started) * 1000)

        log.info(
            "knowledge.crawler.discovery_complete",
            website_url=normalized_url,
            total_urls_discovered=len(urls),
            discovery_duration_ms=duration_ms,
            limit=page_limit,
        )

        return WebsiteDiscoveryResult(
            website_url=normalized_url,
            urls=urls,
            total_urls=len(urls),
            duration_ms=duration_ms,
        )

    async def crawl_and_store_pages(
        self,
        db: Session,
        *,
        organization_id: uuid.UUID,
        knowledge_source_id: uuid.UUID,
        page_urls: list[str],
        created_by: uuid.UUID | None = None,
        document_status: str = DOCUMENT_STATUS_PENDING,
        workers: int | None = None,
    ) -> tuple[list[uuid.UUID], int, ParallelCrawlResult]:
        """Crawl selected page URLs in parallel and persist extracted content."""

        crawl_result = await self.crawl_pages_parallel(page_urls, workers=workers)
        document_ids, skipped = self._store_pages(
            db,
            organization_id=organization_id,
            knowledge_source_id=knowledge_source_id,
            pages=crawl_result.pages,
            created_by=created_by,
            document_status=document_status,
        )
        return document_ids, skipped, crawl_result

    async def crawl_pages_parallel(
        self,
        page_urls: list[str],
        *,
        workers: int | None = None,
    ) -> ParallelCrawlResult:
        """Scrape page URLs concurrently with a semaphore-limited worker pool."""

        unique_urls = list(dict.fromkeys(url.strip() for url in page_urls if url and url.strip()))
        if not unique_urls:
            return ParallelCrawlResult(
                pages=[],
                successful_pages=0,
                failed_pages=0,
                crawl_duration_ms=0,
            )

        worker_count = workers if workers is not None else settings.KNOWLEDGE_PARALLEL_CRAWL_WORKERS
        worker_count = max(1, worker_count)
        semaphore = asyncio.Semaphore(worker_count)
        started = time.perf_counter()

        log.info(
            "knowledge.crawler.parallel_crawl_start",
            total_urls=len(unique_urls),
            workers=worker_count,
        )

        async def _scrape_one(page_url: str) -> CrawlPageContent | None:
            async with semaphore:
                try:
                    return await asyncio.to_thread(
                        self._scrape_page_with_firecrawl,
                        page_url,
                    )
                except Exception:
                    log.exception(
                        "knowledge.crawler.page_scrape_failed",
                        page_url=page_url,
                    )
                    return None

        outcomes = await asyncio.gather(
            *(_scrape_one(page_url) for page_url in unique_urls),
            return_exceptions=True,
        )

        pages: list[CrawlPageContent] = []
        failed_pages = 0
        for page_url, outcome in zip(unique_urls, outcomes):
            if isinstance(outcome, Exception):
                failed_pages += 1
                log.exception(
                    "knowledge.crawler.page_scrape_failed",
                    page_url=page_url,
                    exc_info=outcome,
                )
                continue
            if outcome is None:
                failed_pages += 1
                continue
            pages.append(outcome)

        crawl_duration_ms = int((time.perf_counter() - started) * 1000)
        successful_pages = len(pages)

        log.info(
            "knowledge.crawler.parallel_crawl_complete",
            total_urls=len(unique_urls),
            successful_pages=successful_pages,
            failed_pages=failed_pages,
            crawl_duration_ms=crawl_duration_ms,
            workers=worker_count,
        )

        return ParallelCrawlResult(
            pages=pages,
            successful_pages=successful_pages,
            failed_pages=failed_pages,
            crawl_duration_ms=crawl_duration_ms,
        )

    # ------------------------------------------------------------------
    # Firecrawl map (URL discovery)
    # ------------------------------------------------------------------

    async def _map_with_firecrawl(
        self,
        website_url: str,
        limit: int,
    ) -> list[str]:
        client = self._get_client()

        def _run_map() -> list[str]:
            try:
                response = client.map(url=website_url, limit=limit)
            except Exception as exc:
                log.exception(
                    "knowledge.crawler.firecrawl_map_failed",
                    website_url=website_url,
                    limit=limit,
                )
                raise CrawlerAPIError(str(exc)) from exc

            return self._parse_map_response(response)

        return await asyncio.to_thread(_run_map)

    def _parse_map_response(self, response: Any) -> list[str]:
        links = getattr(response, "links", None)
        if links is None and isinstance(response, dict):
            links = response.get("links")
        if not links:
            return []

        urls: list[str] = []
        seen: set[str] = set()
        for link in links:
            url = self._link_url(link)
            if not url:
                continue
            normalized = url.strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                urls.append(normalized)
        return urls

    @staticmethod
    def _link_url(link: Any) -> str | None:
        if isinstance(link, str):
            return link.strip() or None
        if isinstance(link, dict):
            value = link.get("url")
            return str(value).strip() if value else None
        value = getattr(link, "url", None)
        return str(value).strip() if value else None

    # ------------------------------------------------------------------
    # Firecrawl per-page scrape (parallel content extraction)
    # ------------------------------------------------------------------

    def _scrape_page_with_firecrawl(self, page_url: str) -> CrawlPageContent | None:
        client = self._get_client()

        try:
            response = client.scrape(page_url, formats=["markdown"])
        except Exception as exc:
            log.exception(
                "knowledge.crawler.firecrawl_scrape_failed",
                page_url=page_url,
            )
            raise CrawlerAPIError(str(exc)) from exc

        page = self._parse_crawl_document(response)
        if page is None:
            return None
        if page.source_url:
            return page

        return CrawlPageContent(
            source_url=page_url,
            title=page.title,
            markdown=page.markdown,
            text=page.text,
            metadata=page.metadata,
        )

    # ------------------------------------------------------------------
    # Firecrawl bulk crawl (legacy — not used by parallel ingestion)
    # ------------------------------------------------------------------

    async def _crawl_with_firecrawl(
        self,
        website_url: str,
        limit: int,
    ) -> list[CrawlPageContent]:
        client = self._get_client()

        def _run_crawl() -> list[CrawlPageContent]:
            try:
                from firecrawl.types import ScrapeOptions
            except ImportError:
                ScrapeOptions = None  # type: ignore[misc, assignment]

            kwargs: dict[str, Any] = {"limit": limit}
            if ScrapeOptions is not None:
                kwargs["scrape_options"] = ScrapeOptions(formats=["markdown"])
            else:
                kwargs["scrape_options"] = {"formats": ["markdown"]}
            if settings.FIRECRAWL_POLL_INTERVAL_SECONDS:
                kwargs["poll_interval"] = settings.FIRECRAWL_POLL_INTERVAL_SECONDS

            try:
                response = client.crawl(website_url, **kwargs)
            except Exception as exc:
                log.exception(
                    "knowledge.crawler.firecrawl_failed",
                    website_url=website_url,
                    limit=limit,
                )
                raise CrawlerAPIError(str(exc)) from exc

            return self._parse_crawl_response(response)

        return await asyncio.to_thread(_run_crawl)

    def _parse_crawl_response(self, response: Any) -> list[CrawlPageContent]:
        documents = getattr(response, "data", None)
        if documents is None and isinstance(response, dict):
            documents = response.get("data")
        if not documents:
            return []

        pages: list[CrawlPageContent] = []
        for doc in documents:
            page = self._parse_crawl_document(doc)
            if page is not None:
                pages.append(page)
        return pages

    def _parse_crawl_document(self, doc: Any) -> CrawlPageContent | None:
        markdown = self._doc_value(doc, "markdown") or ""
        metadata = self._doc_value(doc, "metadata") or {}
        if not isinstance(metadata, dict):
            metadata = self._object_to_dict(metadata)

        source_url = (
            self._metadata_value(metadata, "sourceURL", "source_url", "url")
            or self._doc_value(doc, "url")
            or ""
        )
        title = (
            self._metadata_value(metadata, "title", "ogTitle", "og_title")
            or source_url
            or "Untitled page"
        )

        markdown = markdown.strip()
        if not markdown:
            return None

        text = self.markdown_to_text(markdown)
        if not text:
            return None

        return CrawlPageContent(
            source_url=str(source_url).strip(),
            title=str(title).strip()[:255],
            markdown=markdown,
            text=text,
            metadata=metadata,
        )

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _resolve_knowledge_source(
        self,
        db: Session,
        *,
        organization_id: uuid.UUID,
        website_url: str,
        knowledge_source_id: uuid.UUID | None,
        source_name: str | None,
        created_by: uuid.UUID | None,
        page_limit: int,
    ) -> KnowledgeSource:
        if knowledge_source_id is not None:
            source = KnowledgeSourceRepository.get(
                db,
                knowledge_source_id,
                organization_id=organization_id,
            )
            if source is None:
                raise CrawlerValidationError("Knowledge source not found for tenant")
            extra = dict(source.extra_data or {})
            extra.update(
                {
                    "root_url": website_url,
                    "crawl_limit": page_limit,
                    "provider": "firecrawl",
                }
            )
            source.extra_data = extra
            db.flush()
            return source

        name = (source_name or self._default_source_name(website_url)).strip()[:120]
        if not name:
            raise CrawlerValidationError("source_name could not be derived from URL")

        existing = KnowledgeSourceRepository.get_by_name(
            db,
            organization_id=organization_id,
            name=name,
        )
        if existing is not None:
            raise CrawlerValidationError(
                f"A knowledge source named '{name}' already exists"
            )

        source = KnowledgeSource(
            organization_id=organization_id,
            created_by=created_by,
            name=name,
            description=f"Website crawl of {website_url}",
            source_type=KNOWLEDGE_SOURCE_TYPE_URL,
            extra_data={
                "root_url": website_url,
                "crawl_limit": page_limit,
                "provider": "firecrawl",
            },
        )
        return KnowledgeSourceRepository.create(db, source)

    def store_crawled_pages(
        self,
        db: Session,
        *,
        organization_id: uuid.UUID,
        knowledge_source_id: uuid.UUID,
        pages: list[CrawlPageContent],
        created_by: uuid.UUID | None,
        document_status: str = DOCUMENT_STATUS_READY,
    ) -> tuple[list[uuid.UUID], int]:
        return self._store_pages(
            db,
            organization_id=organization_id,
            knowledge_source_id=knowledge_source_id,
            pages=pages,
            created_by=created_by,
            document_status=document_status,
        )

    def _store_pages(
        self,
        db: Session,
        *,
        organization_id: uuid.UUID,
        knowledge_source_id: uuid.UUID,
        pages: list[CrawlPageContent],
        created_by: uuid.UUID | None,
        document_status: str = DOCUMENT_STATUS_READY,
    ) -> tuple[list[uuid.UUID], int]:
        document_ids: list[uuid.UUID] = []
        skipped = 0

        for page in pages:
            if not page.source_url:
                skipped += 1
                continue

            content_hash = hashlib.sha256(page.markdown.encode("utf-8")).hexdigest()
            extra_data = {
                "markdown": page.markdown,
                "text": page.text,
                "firecrawl_metadata": page.metadata,
            }
            now = _utcnow()
            is_ready = document_status == DOCUMENT_STATUS_READY

            existing = KnowledgeDocumentRepository.get_by_source_url(
                db,
                organization_id=organization_id,
                knowledge_source_id=knowledge_source_id,
                source_url=page.source_url,
            )
            if existing is not None:
                hash_unchanged = (
                    existing.content_hash == content_hash
                    and existing.processed_at is not None
                )
                if hash_unchanged:
                    updated_extra = dict(existing.extra_data or {})
                    updated_extra["content_unchanged"] = True
                    existing.extra_data = updated_extra
                    existing.title = page.title
                    existing.status = document_status
                    existing.error_message = None
                    existing.processed_at = None
                    db.flush()
                    document_ids.append(existing.id)
                    continue
                existing.title = page.title
                existing.mime_type = "text/markdown"
                existing.file_size_bytes = len(page.markdown.encode("utf-8"))
                existing.content_hash = content_hash
                existing.status = document_status
                existing.error_message = None
                existing.processed_at = now if is_ready else None
                existing.extra_data = extra_data
                db.flush()
                document_ids.append(existing.id)
                continue

            document = KnowledgeDocument(
                organization_id=organization_id,
                knowledge_source_id=knowledge_source_id,
                created_by=created_by,
                title=page.title,
                source_type=DOCUMENT_SOURCE_TYPE_URL,
                status=document_status,
                source_url=page.source_url,
                mime_type="text/markdown",
                file_size_bytes=len(page.markdown.encode("utf-8")),
                content_hash=content_hash,
                processed_at=now if is_ready else None,
                extra_data=extra_data,
            )
            stored = KnowledgeDocumentRepository.create(db, document)
            document_ids.append(stored.id)

        return document_ids, skipped

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_url(website_url: str) -> str:
        raw = (website_url or "").strip()
        if not raw:
            raise CrawlerValidationError("website_url is required")

        parsed = urlparse(raw if "://" in raw else f"https://{raw}")
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise CrawlerValidationError("website_url must be a valid http(s) URL")
        return parsed.geturl()

    @staticmethod
    def _default_source_name(website_url: str) -> str:
        host = urlparse(website_url).netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        return host or "website"

    @staticmethod
    def markdown_to_text(markdown: str) -> str:
        """Convert Firecrawl markdown into plain text for storage/search."""

        text = markdown.replace("\r\n", "\n").replace("\r", "\n")
        text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
        text = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
        text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.MULTILINE)
        text = re.sub(r"^\s*\d+\.\s+", "", text, flags=re.MULTILINE)
        text = re.sub(r"`([^`]+)`", r"\1", text)
        text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
        text = re.sub(r"\*([^*]+)\*", r"\1", text)
        text = re.sub(r"_{1,2}([^_]+)_{1,2}", r"\1", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
        return "\n".join(line for line in lines if line).strip()

    @staticmethod
    def _doc_value(doc: Any, key: str) -> Any:
        if isinstance(doc, dict):
            return doc.get(key)
        return getattr(doc, key, None)

    @staticmethod
    def _metadata_value(metadata: dict[str, Any], *keys: str) -> Any:
        for key in keys:
            value = metadata.get(key)
            if value:
                return value
        return None

    @staticmethod
    def _object_to_dict(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return value
        if hasattr(value, "model_dump"):
            return value.model_dump()
        if hasattr(value, "__dict__"):
            return {
                k: v
                for k, v in vars(value).items()
                if not k.startswith("_") and v is not None
            }
        return {}

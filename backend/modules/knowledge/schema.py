"""DTOs for knowledge-base vector operations (Pinecone)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class VectorRecord:
    """One embedding row to upsert into Pinecone."""

    id: str
    values: list[float]
    organization_id: uuid.UUID
    knowledge_source_id: uuid.UUID
    document_id: uuid.UUID
    chunk_index: int
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VectorQueryMatch:
    """A single match returned from a similarity query."""

    id: str
    score: float
    metadata: dict[str, Any]


@dataclass(frozen=True)
class VectorUpsertResult:
    """Summary of an upsert batch."""

    upserted_count: int
    namespace: str


@dataclass(frozen=True)
class CrawlPageContent:
    """Clean content extracted from a single crawled page."""

    source_url: str
    title: str
    markdown: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CrawlIngestResult:
    """Summary of a website crawl persisted to the knowledge base."""

    knowledge_source_id: uuid.UUID
    website_url: str
    page_count: int
    document_ids: list[uuid.UUID]
    skipped_count: int
    discovered_url_count: int = 0
    discovery_duration_ms: int = 0
    successful_pages: int = 0
    failed_pages: int = 0
    crawl_duration_ms: int = 0


@dataclass(frozen=True)
class WebsiteDiscoveryResult:
    """URLs discovered for a website via Firecrawl map (not yet crawled)."""

    website_url: str
    urls: list[str]
    total_urls: int
    duration_ms: int


@dataclass(frozen=True)
class PageScoreResult:
    """Priority score for a discovered website URL."""

    url: str
    score: float
    reason: str


@dataclass(frozen=True)
class UrlSelectionResult:
    """Scored and filtered URLs ready for website ingestion."""

    discovered_count: int
    filtered_count: int
    selected_urls: list[str]

    @property
    def selected_count(self) -> int:
        return len(self.selected_urls)


@dataclass(frozen=True)
class ParallelCrawlResult:
    """Summary of parallel per-page website crawling."""

    pages: list[CrawlPageContent]
    successful_pages: int
    failed_pages: int
    crawl_duration_ms: int


@dataclass(frozen=True)
class DocumentIndexResult:
    """Summary of indexing one knowledge document."""

    document_id: uuid.UUID
    chunk_count: int
    vector_count: int
    skipped: bool = False


@dataclass(frozen=True)
class SourceJobResult:
    """Summary of a background website or document ingestion job."""

    knowledge_source_id: uuid.UUID
    organization_id: uuid.UUID
    document_count: int
    indexed_chunks: int
    failed_documents: int
    status: str
    pages_skipped_unchanged: int = 0
    pages_reindexed: int = 0
    pages_discovered: int = 0
    pages_selected: int = 0
    pages_filtered: int = 0

    @property
    def skip_rate(self) -> float:
        """Fraction of processed pages skipped due to unchanged content (0.0–1.0)."""
        processed = self.pages_skipped_unchanged + self.pages_reindexed
        return self.pages_skipped_unchanged / processed if processed > 0 else 0.0


@dataclass(frozen=True)
class RetrievalChunk:
    """One knowledge chunk returned from vector similarity search."""

    vector_id: str
    score: float
    text: str
    knowledge_source_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    chunk_index: int | None = None


@dataclass(frozen=True)
class RetrievalMetrics:
    """Quality and size metrics for one retrieval call."""

    top_score: float | None
    min_score: float | None
    avg_score: float | None
    returned_chunks: int
    filtered_chunks: int
    context_tokens: int


@dataclass(frozen=True)
class RetrievalContext:
    """Ranked knowledge chunks formatted for downstream LLM use."""

    organization_id: uuid.UUID
    query: str
    chunks: list[RetrievalChunk]
    context: str
    metrics: RetrievalMetrics | None = None

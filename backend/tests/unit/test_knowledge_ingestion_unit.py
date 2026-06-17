"""Unit tests for knowledge ingestion and processing jobs."""

from __future__ import annotations

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from modules.knowledge.ingestion_service import KnowledgeIngestionService
from modules.knowledge.model import (
    DOCUMENT_STATUS_PENDING,
    DOCUMENT_STATUS_READY,
    KNOWLEDGE_SOURCE_STATUS_COMPLETED,
    KNOWLEDGE_SOURCE_STATUS_FAILED,
    KNOWLEDGE_SOURCE_STATUS_PROCESSING,
    KNOWLEDGE_SOURCE_TYPE_URL,
    KnowledgeDocument,
    KnowledgeSource,
)
from modules.knowledge.processor_service import KnowledgeProcessorService
from modules.knowledge.schema import CrawlIngestResult, DocumentIndexResult, ParallelCrawlResult, UrlSelectionResult


pytestmark = pytest.mark.unit


def _source(**overrides) -> KnowledgeSource:
    defaults = dict(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        name="example.com",
        source_type=KNOWLEDGE_SOURCE_TYPE_URL,
        status=KNOWLEDGE_SOURCE_STATUS_PROCESSING,
        extra_data={"root_url": "https://example.com"},
        created_by=None,
    )
    defaults.update(overrides)
    return KnowledgeSource(**defaults)


def _document(**overrides) -> KnowledgeDocument:
    defaults = dict(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        knowledge_source_id=uuid.uuid4(),
        title="Page",
        source_type="url",
        status=DOCUMENT_STATUS_PENDING,
        extra_data={"text": "Hello world. " * 20},
    )
    defaults.update(overrides)
    return KnowledgeDocument(**defaults)


def test_index_document_chunks_embeds_and_marks_ready():
    db = MagicMock()
    org_id = uuid.uuid4()
    document = _document(organization_id=org_id)

    chunker = MagicMock()
    chunker.chunk_text.return_value = ["chunk one", "chunk two"]
    embedder = MagicMock()
    embedder.embed_texts = AsyncMock(return_value=[[0.1, 0.2], [0.3, 0.4]])
    pinecone = MagicMock()
    pinecone.is_configured = MagicMock(return_value=True)
    pinecone.delete_by_document = AsyncMock()
    pinecone.upsert_vectors = AsyncMock()

    service = KnowledgeProcessorService(
        chunker=chunker,
        embedder=embedder,
        pinecone=pinecone,
    )

    with patch(
        "modules.knowledge.processor_service.KnowledgeDocumentRepository.get",
        return_value=document,
    ):
        result = asyncio.run(
            service.index_document(
                db,
                organization_id=org_id,
                document_id=document.id,
            )
        )

    assert result.chunk_count == 2
    assert result.vector_count == 2
    assert document.status == DOCUMENT_STATUS_READY
    pinecone.upsert_vectors.assert_awaited_once()


def test_index_document_failure_marks_document_failed():
    db = MagicMock()
    org_id = uuid.uuid4()
    document = _document(organization_id=org_id, extra_data={})

    service = KnowledgeProcessorService(
        chunker=MagicMock(),
        embedder=MagicMock(),
        pinecone=MagicMock(),
    )

    with (
        patch(
            "modules.knowledge.processor_service.KnowledgeDocumentRepository.get",
            return_value=document,
        ),
        pytest.raises(Exception),
    ):
        asyncio.run(
            service.index_document(
                db,
                organization_id=org_id,
                document_id=document.id,
            )
        )

    assert document.status == "failed"
    assert document.error_message


def test_run_website_job_scores_and_filters_discovered_urls():
    db = MagicMock()
    source = _source()
    org_id = source.organization_id

    crawler = MagicMock()
    crawler.crawl_website = AsyncMock(
        return_value=CrawlIngestResult(
            knowledge_source_id=source.id,
            website_url="https://example.com",
            page_count=0,
            document_ids=[],
            skipped_count=0,
            discovered_url_count=4,
            discovery_duration_ms=90,
        )
    )
    crawler.get_discovered_urls = MagicMock(
        side_effect=[
            [
                "https://example.com/blog",
                "https://example.com/about",
                "https://example.com/privacy",
                "https://example.com/pricing",
            ],
            [
                "https://example.com/about",
                "https://example.com/pricing",
                "https://example.com/blog",
            ],
        ]
    )
    crawler.set_discovered_urls = MagicMock()
    crawler.crawl_and_store_pages = AsyncMock(
        return_value=(
            [],
            0,
            ParallelCrawlResult(
                pages=[],
                successful_pages=0,
                failed_pages=3,
                crawl_duration_ms=50,
            ),
        )
    )
    service = KnowledgeIngestionService(crawler=crawler, processor=MagicMock())

    with patch(
        "modules.knowledge.ingestion_service.KnowledgeSourceRepository.get",
        return_value=source,
    ):
        result = asyncio.run(
            service.run_website_job(
                db,
                organization_id=org_id,
                knowledge_source_id=source.id,
            )
        )

    assert result.status == KNOWLEDGE_SOURCE_STATUS_FAILED
    assert source.extra_data["discovered_url_count"] == 4
    assert source.extra_data["selected_url_count"] == 3
    assert source.extra_data["filtered_url_count"] == 1
    assert source.extra_data["failed_pages"] == 3
    crawler.set_discovered_urls.assert_called_once_with(
        source.id,
        [
            "https://example.com/about",
            "https://example.com/pricing",
            "https://example.com/blog",
        ],
    )
    crawler.crawl_and_store_pages.assert_awaited_once()


def test_run_website_job_parallel_crawl_then_indexes():
    db = MagicMock()
    source = _source()
    org_id = source.organization_id
    doc_id = uuid.uuid4()

    crawler = MagicMock()
    crawler.crawl_website = AsyncMock(
        return_value=CrawlIngestResult(
            knowledge_source_id=source.id,
            website_url="https://example.com",
            page_count=0,
            document_ids=[],
            skipped_count=0,
            discovered_url_count=3,
            discovery_duration_ms=120,
        )
    )
    crawler.get_discovered_urls = MagicMock(
        side_effect=[
            [
                "https://example.com/",
                "https://example.com/about",
                "https://example.com/contact",
            ],
            [
                "https://example.com/about",
                "https://example.com/",
                "https://example.com/contact",
            ],
        ]
    )
    crawler.set_discovered_urls = MagicMock()
    crawler.crawl_and_store_pages = AsyncMock(
        return_value=(
            [doc_id],
            0,
            ParallelCrawlResult(
                pages=[],
                successful_pages=3,
                failed_pages=0,
                crawl_duration_ms=250,
            ),
        )
    )
    page_scorer = MagicMock()
    page_scorer.select_urls = MagicMock(
        return_value=UrlSelectionResult(
            discovered_count=3,
            filtered_count=0,
            selected_urls=[
                "https://example.com/about",
                "https://example.com/",
                "https://example.com/contact",
            ],
        )
    )
    processor = MagicMock()
    processor.index_document = AsyncMock(
        return_value=DocumentIndexResult(
            document_id=doc_id,
            chunk_count=2,
            vector_count=2,
        )
    )
    service = KnowledgeIngestionService(
        crawler=crawler,
        processor=processor,
        page_scorer=page_scorer,
    )

    with patch(
        "modules.knowledge.ingestion_service.KnowledgeSourceRepository.get",
        return_value=source,
    ):
        result = asyncio.run(
            service.run_website_job(
                db,
                organization_id=org_id,
                knowledge_source_id=source.id,
            )
        )

    assert result.status == KNOWLEDGE_SOURCE_STATUS_COMPLETED
    assert result.document_count == 1
    assert result.indexed_chunks == 2
    assert source.extra_data["successful_pages"] == 3
    assert source.extra_data["failed_pages"] == 0
    assert source.extra_data["crawl_duration_ms"] == 250
    crawler.crawl_website.assert_awaited_once()
    page_scorer.select_urls.assert_called_once()
    crawler.crawl_and_store_pages.assert_awaited_once()
    processor.index_document.assert_awaited_once()


def test_run_website_job_crawls_then_indexes_documents():
    db = MagicMock()
    source = _source()
    org_id = source.organization_id
    doc_id = uuid.uuid4()

    crawler = MagicMock()
    crawler.crawl_website = AsyncMock(
        return_value=CrawlIngestResult(
            knowledge_source_id=source.id,
            website_url="https://example.com",
            page_count=0,
            document_ids=[],
            skipped_count=0,
            discovered_url_count=1,
            discovery_duration_ms=80,
        )
    )
    crawler.get_discovered_urls = MagicMock(
        side_effect=[
            ["https://example.com/about"],
            ["https://example.com/about"],
        ]
    )
    crawler.set_discovered_urls = MagicMock()
    crawler.crawl_and_store_pages = AsyncMock(
        return_value=(
            [doc_id],
            0,
            ParallelCrawlResult(
                pages=[],
                successful_pages=1,
                failed_pages=0,
                crawl_duration_ms=90,
            ),
        )
    )
    processor = MagicMock()
    processor.index_document = AsyncMock(
        return_value=DocumentIndexResult(
            document_id=doc_id,
            chunk_count=3,
            vector_count=3,
        )
    )
    service = KnowledgeIngestionService(crawler=crawler, processor=processor)

    with patch(
        "modules.knowledge.ingestion_service.KnowledgeSourceRepository.get",
        return_value=source,
    ):
        result = asyncio.run(
            service.run_website_job(
                db,
                organization_id=org_id,
                knowledge_source_id=source.id,
            )
        )

    assert result.status == KNOWLEDGE_SOURCE_STATUS_COMPLETED
    assert result.document_count == 1
    assert result.indexed_chunks == 3
    crawler.crawl_website.assert_awaited_once()
    processor.index_document.assert_awaited_once()


def test_run_document_job_creates_document_and_indexes():
    db = MagicMock()
    source = _source(
        source_type="upload",
        extra_data={"storage_key": "org/docs/file.pdf", "filename": "file.pdf"},
    )
    org_id = source.organization_id
    created = _document(
        organization_id=org_id,
        knowledge_source_id=source.id,
        storage_key="org/docs/file.pdf",
        extra_data={},
    )

    processor = MagicMock()
    processor.index_document = AsyncMock(
        return_value=DocumentIndexResult(
            document_id=created.id,
            chunk_count=2,
            vector_count=2,
        )
    )
    service = KnowledgeIngestionService(crawler=MagicMock(), processor=processor)

    with (
        patch(
            "modules.knowledge.ingestion_service.KnowledgeSourceRepository.get",
            return_value=source,
        ),
        patch(
            "modules.knowledge.ingestion_service.KnowledgeDocumentRepository.get_by_source_url",
            return_value=None,
        ),
        patch(
            "modules.knowledge.ingestion_service.KnowledgeDocumentRepository.create",
            return_value=created,
        ),
    ):
        result = asyncio.run(
            service.run_document_job(
                db,
                organization_id=org_id,
                knowledge_source_id=source.id,
            )
        )

    assert result.status == KNOWLEDGE_SOURCE_STATUS_COMPLETED
    assert result.document_count == 1
    processor.index_document.assert_awaited_once()


def test_run_website_job_marks_source_failed_when_indexing_fails():
    db = MagicMock()
    source = _source()
    org_id = source.organization_id
    doc_id = uuid.uuid4()

    crawler = MagicMock()
    crawler.crawl_website = AsyncMock(
        return_value=CrawlIngestResult(
            knowledge_source_id=source.id,
            website_url="https://example.com",
            page_count=0,
            document_ids=[],
            skipped_count=0,
            discovered_url_count=1,
            discovery_duration_ms=80,
        )
    )
    crawler.get_discovered_urls = MagicMock(
        side_effect=[
            ["https://example.com/about"],
            ["https://example.com/about"],
        ]
    )
    crawler.set_discovered_urls = MagicMock()
    crawler.crawl_and_store_pages = AsyncMock(
        return_value=(
            [doc_id],
            0,
            ParallelCrawlResult(
                pages=[],
                successful_pages=1,
                failed_pages=0,
                crawl_duration_ms=90,
            ),
        )
    )
    processor = MagicMock()
    processor.index_document = AsyncMock(side_effect=RuntimeError("embed failed"))
    service = KnowledgeIngestionService(crawler=crawler, processor=processor)

    with patch(
        "modules.knowledge.ingestion_service.KnowledgeSourceRepository.get",
        return_value=source,
    ):
        result = asyncio.run(
            service.run_website_job(
                db,
                organization_id=org_id,
                knowledge_source_id=source.id,
            )
        )

    assert result.status == KNOWLEDGE_SOURCE_STATUS_FAILED
    assert result.failed_documents == 1
    assert source.status == KNOWLEDGE_SOURCE_STATUS_FAILED

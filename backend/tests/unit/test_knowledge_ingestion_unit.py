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
from modules.knowledge.schema import CrawlIngestResult, DocumentIndexResult, ParallelCrawlResult, SourceJobResult, UrlSelectionResult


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


def test_index_document_skips_unchanged_content():
    """When content_unchanged=True the processor must skip chunk/embed/Pinecone work."""
    db = MagicMock()
    org_id = uuid.uuid4()
    document = _document(
        organization_id=org_id,
        extra_data={"content_unchanged": True, "text": "Hello world. " * 20},
        source_url="https://example.com/about",
        content_hash="abc123",
    )

    chunker = MagicMock()
    embedder = MagicMock()
    pinecone = MagicMock()
    pinecone.is_configured = MagicMock(return_value=True)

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
            service.index_document(db, organization_id=org_id, document_id=document.id)
        )

    assert result.skipped is True
    assert result.chunk_count == 0
    assert result.vector_count == 0
    assert document.status == DOCUMENT_STATUS_READY
    assert document.extra_data.get("content_unchanged") is None
    chunker.chunk_text.assert_not_called()
    embedder.embed_texts.assert_not_called()
    pinecone.upsert_vectors.assert_not_called()
    pinecone.delete_by_document.assert_not_called()


def test_skip_rate_is_fraction_of_skipped_over_processed():
    """skip_rate must equal skipped / (skipped + reindexed); 0 when nothing processed."""
    all_skipped = SourceJobResult(
        knowledge_source_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        document_count=4,
        indexed_chunks=0,
        failed_documents=0,
        status="completed",
        pages_skipped_unchanged=4,
        pages_reindexed=0,
    )
    mixed = SourceJobResult(
        knowledge_source_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        document_count=4,
        indexed_chunks=10,
        failed_documents=0,
        status="completed",
        pages_skipped_unchanged=1,
        pages_reindexed=3,
    )
    none_processed = SourceJobResult(
        knowledge_source_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        document_count=0,
        indexed_chunks=0,
        failed_documents=0,
        status="failed",
    )

    assert all_skipped.skip_rate == 1.0
    assert mixed.skip_rate == pytest.approx(0.25)
    assert none_processed.skip_rate == 0.0


def test_index_source_documents_counts_skipped_and_reindexed():
    """pages_skipped_unchanged and pages_reindexed must be tallied correctly."""
    db = MagicMock()
    source = _source()
    org_id = source.organization_id
    doc_ids = [uuid.uuid4(), uuid.uuid4(), uuid.uuid4()]

    async def _fake_index(worker_db, *, organization_id, document_id):
        if document_id == doc_ids[0]:
            return DocumentIndexResult(document_id=document_id, chunk_count=0, vector_count=0, skipped=True)
        return DocumentIndexResult(document_id=document_id, chunk_count=3, vector_count=3)

    processor = MagicMock()
    processor.index_document = _fake_index
    service = KnowledgeIngestionService(processor=processor, crawler=MagicMock())

    with patch("modules.knowledge.ingestion_service.SessionLocal", return_value=MagicMock()):
        result = asyncio.run(
            service._index_source_documents(
                db, organization_id=org_id, source=source, document_ids=doc_ids
            )
        )

    assert result.pages_skipped_unchanged == 1
    assert result.pages_reindexed == 2
    assert result.skip_rate == pytest.approx(1 / 3)


def test_index_document_offloads_chunking_to_thread():
    """chunk_text must be called via asyncio.to_thread, not on the event loop."""
    db = MagicMock()
    org_id = uuid.uuid4()
    document = _document(organization_id=org_id)

    chunker = MagicMock()
    chunker.chunk_text.return_value = ["chunk one"]
    embedder = MagicMock()
    embedder.embed_texts = AsyncMock(return_value=[[0.1]])
    pinecone = MagicMock()
    pinecone.is_configured = MagicMock(return_value=False)

    service = KnowledgeProcessorService(
        chunker=chunker,
        embedder=embedder,
        pinecone=pinecone,
    )

    offloaded_funcs: list = []

    async def _capture_to_thread(func, *args, **kwargs):
        offloaded_funcs.append(func)
        return func(*args, **kwargs)

    with (
        patch(
            "modules.knowledge.processor_service.KnowledgeDocumentRepository.get",
            return_value=document,
        ),
        patch(
            "modules.knowledge.processor_service.asyncio.to_thread",
            side_effect=_capture_to_thread,
        ),
    ):
        asyncio.run(
            service.index_document(
                db,
                organization_id=org_id,
                document_id=document.id,
            )
        )

    assert chunker.chunk_text in offloaded_funcs, (
        "chunk_text must be offloaded via asyncio.to_thread to avoid blocking the event loop"
    )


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

    _s = MagicMock()
    _s.CRAWL4AI_ENABLED = False
    _s.FIRECRAWL_DEFAULT_CRAWL_LIMIT = 25
    _s.KNOWLEDGE_MAX_INDEXED_PAGES = 50
    _s.KNOWLEDGE_PARALLEL_CRAWL_WORKERS = 4

    with (
        patch("modules.knowledge.ingestion_service.settings", _s),
        patch(
            "modules.knowledge.ingestion_service.KnowledgeSourceRepository.get",
            return_value=source,
        ),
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
    # blog is now IGNORE (not low-priority), so only about+pricing survive scoring
    assert source.extra_data["selected_url_count"] == 2
    assert source.extra_data["filtered_url_count"] == 2
    assert source.extra_data["failed_pages"] == 3
    crawler.set_discovered_urls.assert_called_once_with(
        source.id,
        [
            "https://example.com/about",
            "https://example.com/pricing",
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

    _s = MagicMock()
    _s.CRAWL4AI_ENABLED = False
    _s.FIRECRAWL_DEFAULT_CRAWL_LIMIT = 25
    _s.KNOWLEDGE_MAX_INDEXED_PAGES = 50
    _s.KNOWLEDGE_PARALLEL_CRAWL_WORKERS = 4

    with (
        patch("modules.knowledge.ingestion_service.settings", _s),
        patch(
            "modules.knowledge.ingestion_service.KnowledgeSourceRepository.get",
            return_value=source,
        ),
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
    assert result.pages_discovered == 3
    assert result.pages_selected == 3
    assert result.pages_filtered == 0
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

    _s = MagicMock()
    _s.CRAWL4AI_ENABLED = False
    _s.FIRECRAWL_DEFAULT_CRAWL_LIMIT = 25
    _s.KNOWLEDGE_MAX_INDEXED_PAGES = 50
    _s.KNOWLEDGE_PARALLEL_CRAWL_WORKERS = 4

    with (
        patch("modules.knowledge.ingestion_service.settings", _s),
        patch(
            "modules.knowledge.ingestion_service.KnowledgeSourceRepository.get",
            return_value=source,
        ),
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
    assert result.pages_discovered == 1
    assert result.pages_selected == 1
    assert result.pages_filtered == 0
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


def test_indexing_workers_receive_isolated_sessions():
    """Each concurrent _index_one worker must get its own session, not the outer db."""
    db = MagicMock()
    source = _source()
    org_id = source.organization_id
    doc_ids = [uuid.uuid4(), uuid.uuid4()]

    sessions_used: list = []

    async def _capture_session(worker_db, *, organization_id, document_id):
        sessions_used.append(worker_db)
        return DocumentIndexResult(document_id=document_id, chunk_count=1, vector_count=1)

    mock_sessions = [MagicMock(name=f"worker_db_{i}") for i in range(len(doc_ids))]
    factory_calls: list = []

    def _session_factory():
        s = mock_sessions[len(factory_calls)]
        factory_calls.append(s)
        return s

    processor = MagicMock()
    processor.index_document = _capture_session
    service = KnowledgeIngestionService(processor=processor, crawler=MagicMock())

    with patch("modules.knowledge.ingestion_service.SessionLocal", side_effect=_session_factory):
        asyncio.run(
            service._index_source_documents(
                db,
                organization_id=org_id,
                source=source,
                document_ids=doc_ids,
            )
        )

    assert len(sessions_used) == len(doc_ids), "every document must be processed"
    assert all(s is not db for s in sessions_used), "workers must not share the outer db session"
    assert len({id(s) for s in sessions_used}) == len(doc_ids), (
        "each worker must receive a distinct isolated session"
    )
    for s in mock_sessions:
        s.commit.assert_called_once()
        s.close.assert_called_once()


def test_run_website_job_commits_before_worker_sessions_start():
    """db.commit() must be called after _store_pages and before any worker_db is created.

    Rationale: _store_pages writes content_unchanged flags and acquires PostgreSQL row
    locks via db.flush().  Worker sessions cannot see uncommitted writes (READ COMMITTED)
    and will block waiting on those locks.  Committing first releases the locks and makes
    the flags visible so the deduplication skip path can fire.
    """
    db = MagicMock()
    source = _source()
    org_id = source.organization_id
    doc_id = uuid.uuid4()

    call_order: list[str] = []
    db.commit.side_effect = lambda: call_order.append("db.commit")

    crawler = MagicMock()
    crawler.crawl_website = AsyncMock(
        return_value=CrawlIngestResult(
            knowledge_source_id=source.id,
            website_url="https://example.com",
            page_count=0,
            document_ids=[],
            skipped_count=0,
            discovered_url_count=1,
            discovery_duration_ms=50,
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
                crawl_duration_ms=100,
            ),
        )
    )
    processor = MagicMock()
    processor.index_document = AsyncMock(
        return_value=DocumentIndexResult(document_id=doc_id, chunk_count=1, vector_count=1)
    )

    def _session_factory():
        call_order.append("worker_session_created")
        return MagicMock()

    service = KnowledgeIngestionService(crawler=crawler, processor=processor)

    _s = MagicMock()
    _s.CRAWL4AI_ENABLED = False
    _s.FIRECRAWL_DEFAULT_CRAWL_LIMIT = 25
    _s.KNOWLEDGE_MAX_INDEXED_PAGES = 50
    _s.KNOWLEDGE_PARALLEL_CRAWL_WORKERS = 4

    with (
        patch("modules.knowledge.ingestion_service.settings", _s),
        patch(
            "modules.knowledge.ingestion_service.KnowledgeSourceRepository.get",
            return_value=source,
        ),
        patch(
            "modules.knowledge.ingestion_service.SessionLocal",
            side_effect=_session_factory,
        ),
    ):
        asyncio.run(
            service.run_website_job(db, organization_id=org_id, knowledge_source_id=source.id)
        )

    assert "db.commit" in call_order, "db.commit() must be called within run_website_job"
    assert "worker_session_created" in call_order, "at least one worker session must be created"
    first_commit = next(i for i, e in enumerate(call_order) if e == "db.commit")
    first_worker = next(i for i, e in enumerate(call_order) if e == "worker_session_created")
    assert first_commit < first_worker, (
        "db.commit() must complete before any worker SessionLocal() call; "
        "found commit at position %d, first worker at %d in %s"
        % (first_commit, first_worker, call_order)
    )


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

    _s = MagicMock()
    _s.CRAWL4AI_ENABLED = False
    _s.FIRECRAWL_DEFAULT_CRAWL_LIMIT = 25
    _s.KNOWLEDGE_MAX_INDEXED_PAGES = 50
    _s.KNOWLEDGE_PARALLEL_CRAWL_WORKERS = 4

    with (
        patch("modules.knowledge.ingestion_service.settings", _s),
        patch(
            "modules.knowledge.ingestion_service.KnowledgeSourceRepository.get",
            return_value=source,
        ),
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

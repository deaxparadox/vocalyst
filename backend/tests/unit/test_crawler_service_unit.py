"""Unit tests for :mod:`modules.knowledge.crawler_service`."""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from modules.knowledge.crawler_service import CrawlerService
from modules.knowledge.exceptions import (
    CrawlerConfigError,
    CrawlerValidationError,
)
from modules.knowledge.model import (
    DOCUMENT_SOURCE_TYPE_URL,
    DOCUMENT_STATUS_READY,
    KNOWLEDGE_SOURCE_TYPE_URL,
    KnowledgeDocument,
    KnowledgeSource,
)
from modules.knowledge.schema import CrawlPageContent


pytestmark = pytest.mark.unit


def _mock_firecrawl_map_client(links: list) -> MagicMock:
    client = MagicMock()
    client.map.return_value = SimpleNamespace(links=links)
    return client


def _mock_firecrawl_client(pages: list[dict]) -> MagicMock:
    docs = []
    for page in pages:
        docs.append(
            SimpleNamespace(
                markdown=page["markdown"],
                metadata=page.get("metadata", {}),
                url=page.get("url"),
            )
        )
    client = MagicMock()
    client.crawl.return_value = SimpleNamespace(data=docs)
    return client


def test_is_configured_requires_enabled_and_api_key():
    with patch("modules.knowledge.crawler_service.settings") as settings:
        settings.FIRECRAWL_ENABLED = False
        settings.FIRECRAWL_API_KEY = "fc-test"
        assert CrawlerService.is_configured() is False

        settings.FIRECRAWL_ENABLED = True
        settings.FIRECRAWL_API_KEY = ""
        assert CrawlerService.is_configured() is False

        settings.FIRECRAWL_API_KEY = "fc-test"
        assert CrawlerService.is_configured() is True


def test_normalize_url_adds_https_scheme():
    assert CrawlerService._normalize_url("example.com") == "https://example.com"


def test_normalize_url_rejects_invalid():
    with pytest.raises(CrawlerValidationError, match="website_url is required"):
        CrawlerService._normalize_url("")


def test_markdown_to_text_strips_markdown_syntax():
    raw = "# Title\n\nHello [world](https://example.com).\n\n- item one"
    text = CrawlerService.markdown_to_text(raw)
    assert "Title" in text
    assert "Hello world" in text
    assert "item one" in text
    assert "[" not in text


def test_parse_crawl_document_skips_empty_markdown():
    service = CrawlerService(firecrawl_client=MagicMock())
    assert service._parse_crawl_document(SimpleNamespace(markdown="  ")) is None


def test_parse_crawl_document_extracts_fields():
    service = CrawlerService(firecrawl_client=MagicMock())
    doc = SimpleNamespace(
        markdown="# Home\n\nWelcome.",
        metadata={"sourceURL": "https://example.com/", "title": "Home"},
    )
    page = service._parse_crawl_document(doc)
    assert page is not None
    assert page.source_url == "https://example.com/"
    assert page.title == "Home"
    assert "Welcome." in page.text


def test_parse_map_response_extracts_urls_from_objects_and_strings():
    service = CrawlerService(firecrawl_client=MagicMock())
    response = SimpleNamespace(
        links=[
            {"url": "https://example.com/"},
            SimpleNamespace(url="https://example.com/about"),
            "https://example.com/contact",
            {"url": "https://example.com/"},  # duplicate
            {"title": "no url"},
        ]
    )
    urls = service._parse_map_response(response)
    assert urls == [
        "https://example.com/",
        "https://example.com/about",
        "https://example.com/contact",
    ]


def test_discover_website_urls_calls_firecrawl_map():
    client = _mock_firecrawl_map_client(
        [
            {"url": "https://example.com/"},
            {"url": "https://example.com/about"},
        ]
    )
    service = CrawlerService(firecrawl_client=client)

    with patch("modules.knowledge.crawler_service.settings") as settings:
        settings.FIRECRAWL_ENABLED = True
        settings.FIRECRAWL_API_KEY = "fc-test"
        settings.FIRECRAWL_DEFAULT_CRAWL_LIMIT = 25

        result = asyncio.run(
            service.discover_website_urls("https://example.com")
        )

    assert result.website_url == "https://example.com"
    assert result.total_urls == 2
    assert result.urls == [
        "https://example.com/",
        "https://example.com/about",
    ]
    assert result.duration_ms >= 0
    client.map.assert_called_once_with(url="https://example.com", limit=25)
    client.crawl.assert_not_called()


def test_crawl_website_discovers_urls_without_crawling():
    org_id = uuid.uuid4()
    source_id = uuid.uuid4()
    db = MagicMock()

    created_source = KnowledgeSource(
        id=source_id,
        organization_id=org_id,
        name="example.com",
        source_type=KNOWLEDGE_SOURCE_TYPE_URL,
    )

    client = _mock_firecrawl_map_client(
        [
            {"url": "https://example.com/"},
            {"url": "https://example.com/about"},
        ]
    )
    service = CrawlerService(firecrawl_client=client)

    with (
        patch("modules.knowledge.crawler_service.settings") as settings,
        patch(
            "modules.knowledge.crawler_service.KnowledgeSourceRepository.get_by_name",
            return_value=None,
        ),
        patch(
            "modules.knowledge.crawler_service.KnowledgeSourceRepository.create",
            return_value=created_source,
        ) as create_source,
        patch(
            "modules.knowledge.crawler_service.KnowledgeDocumentRepository.create",
        ) as create_document,
    ):
        settings.FIRECRAWL_ENABLED = True
        settings.FIRECRAWL_API_KEY = "fc-test"
        settings.FIRECRAWL_DEFAULT_CRAWL_LIMIT = 10
        settings.FIRECRAWL_POLL_INTERVAL_SECONDS = 1
        settings.FIRECRAWL_API_URL = ""

        result = asyncio.run(
            service.crawl_website(
                db,
                organization_id=org_id,
                website_url="https://example.com",
            )
        )

    assert result.knowledge_source_id == source_id
    assert result.page_count == 0
    assert result.document_ids == []
    assert result.skipped_count == 0
    assert result.discovered_url_count == 2
    assert result.discovery_duration_ms >= 0
    assert service.get_discovered_urls(source_id) == [
        "https://example.com/",
        "https://example.com/about",
    ]
    create_source.assert_called_once()
    create_document.assert_not_called()
    client.map.assert_called_once()
    client.crawl.assert_not_called()


def test_crawl_website_uses_existing_source_for_discovery():
    org_id = uuid.uuid4()
    source_id = uuid.uuid4()
    db = MagicMock()

    existing_source = KnowledgeSource(
        id=source_id,
        organization_id=org_id,
        name="example.com",
        source_type=KNOWLEDGE_SOURCE_TYPE_URL,
        extra_data={"root_url": "https://example.com"},
    )
    client = _mock_firecrawl_map_client(
        [{"url": "https://example.com/about"}]
    )
    service = CrawlerService(firecrawl_client=client)

    with (
        patch("modules.knowledge.crawler_service.settings") as settings,
        patch(
            "modules.knowledge.crawler_service.KnowledgeSourceRepository.get",
            return_value=existing_source,
        ),
        patch(
            "modules.knowledge.crawler_service.KnowledgeDocumentRepository.create",
        ) as create_document,
    ):
        settings.FIRECRAWL_ENABLED = True
        settings.FIRECRAWL_API_KEY = "fc-test"
        settings.FIRECRAWL_DEFAULT_CRAWL_LIMIT = 5
        settings.FIRECRAWL_POLL_INTERVAL_SECONDS = 1
        settings.FIRECRAWL_API_URL = ""

        result = asyncio.run(
            service.crawl_website(
                db,
                organization_id=org_id,
                website_url="https://example.com",
                knowledge_source_id=source_id,
            )
        )

    assert result.page_count == 0
    assert result.discovered_url_count == 1
    assert existing_source.extra_data["provider"] == "firecrawl"
    create_document.assert_not_called()
    client.crawl.assert_not_called()


def test_store_pages_updates_existing_document_by_source_url():
    org_id = uuid.uuid4()
    source_id = uuid.uuid4()
    db = MagicMock()

    existing_doc = KnowledgeDocument(
        id=uuid.uuid4(),
        organization_id=org_id,
        knowledge_source_id=source_id,
        title="Old",
        source_type=DOCUMENT_SOURCE_TYPE_URL,
        status=DOCUMENT_STATUS_READY,
        source_url="https://example.com/",
        extra_data={"markdown": "old"},
    )
    service = CrawlerService(firecrawl_client=MagicMock())
    pages = [
        CrawlPageContent(
            source_url="https://example.com/",
            title="Home",
            markdown="# Home\n\nUpdated content.",
            text="Updated content.",
        )
    ]

    with (
        patch(
            "modules.knowledge.crawler_service.KnowledgeDocumentRepository.get_by_source_url",
            return_value=existing_doc,
        ),
        patch(
            "modules.knowledge.crawler_service.KnowledgeDocumentRepository.create",
        ) as create_document,
    ):
        ids, skipped = service._store_pages(
            db,
            organization_id=org_id,
            knowledge_source_id=source_id,
            pages=pages,
            created_by=None,
        )

    assert ids == [existing_doc.id]
    assert skipped == 0
    assert existing_doc.title == "Home"
    assert existing_doc.extra_data["markdown"].startswith("# Home")
    create_document.assert_not_called()


def test_crawl_website_not_configured_raises():
    service = CrawlerService()
    with (
        patch("modules.knowledge.crawler_service.settings") as settings,
        pytest.raises(CrawlerConfigError),
    ):
        settings.FIRECRAWL_ENABLED = False
        settings.FIRECRAWL_API_KEY = ""
        asyncio.run(
            service.crawl_website(
                MagicMock(),
                organization_id=uuid.uuid4(),
                website_url="https://example.com",
            )
        )


def test_store_pages_skips_pages_without_source_url():
    service = CrawlerService(firecrawl_client=MagicMock())
    db = MagicMock()
    pages = [
        CrawlPageContent(
            source_url="",
            title="Missing URL",
            markdown="# Missing",
            text="Missing",
        )
    ]
    ids, skipped = service._store_pages(
        db,
        organization_id=uuid.uuid4(),
        knowledge_source_id=uuid.uuid4(),
        pages=pages,
        created_by=None,
    )
    assert ids == []
    assert skipped == 1


def _scrape_document(url: str, *, markdown: str = "# Page\n\nBody text."):
    return SimpleNamespace(
        markdown=markdown,
        metadata={"sourceURL": url, "title": "Page"},
    )


def test_crawl_pages_parallel_scrapes_all_urls():
    client = MagicMock()
    client.scrape.side_effect = [
        _scrape_document("https://example.com/about"),
        _scrape_document("https://example.com/pricing"),
    ]
    service = CrawlerService(firecrawl_client=client)

    with patch("modules.knowledge.crawler_service.settings") as settings:
        settings.FIRECRAWL_ENABLED = True
        settings.FIRECRAWL_API_KEY = "fc-test"
        settings.KNOWLEDGE_PARALLEL_CRAWL_WORKERS = 10

        result = asyncio.run(
            service.crawl_pages_parallel(
                [
                    "https://example.com/about",
                    "https://example.com/pricing",
                ]
            )
        )

    assert result.successful_pages == 2
    assert result.failed_pages == 0
    assert result.crawl_duration_ms >= 0
    assert len(result.pages) == 2
    assert client.scrape.call_count == 2


def test_crawl_pages_parallel_handles_failures_gracefully():
    client = MagicMock()

    def _scrape(url: str, **_kwargs):
        if "bad" in url:
            raise RuntimeError("scrape failed")
        if "empty" in url:
            return SimpleNamespace(markdown="  ", metadata={})
        return _scrape_document(url)

    client.scrape.side_effect = _scrape
    service = CrawlerService(firecrawl_client=client)

    with patch("modules.knowledge.crawler_service.settings") as settings:
        settings.FIRECRAWL_ENABLED = True
        settings.FIRECRAWL_API_KEY = "fc-test"
        settings.KNOWLEDGE_PARALLEL_CRAWL_WORKERS = 10

        result = asyncio.run(
            service.crawl_pages_parallel(
                [
                    "https://example.com/good",
                    "https://example.com/bad",
                    "https://example.com/empty",
                ]
            )
        )

    assert result.successful_pages == 1
    assert result.failed_pages == 2
    assert result.pages[0].source_url == "https://example.com/good"


def test_crawl_pages_parallel_respects_worker_limit():
    import threading
    import time

    client = MagicMock()
    active = 0
    peak = 0
    lock = threading.Lock()

    def _slow_scrape(url: str, **_kwargs):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return _scrape_document(url)

    client.scrape.side_effect = _slow_scrape
    service = CrawlerService(firecrawl_client=client)
    urls = [f"https://example.com/page-{index}" for index in range(6)]

    with patch("modules.knowledge.crawler_service.settings") as settings:
        settings.FIRECRAWL_ENABLED = True
        settings.FIRECRAWL_API_KEY = "fc-test"
        settings.KNOWLEDGE_PARALLEL_CRAWL_WORKERS = 2

        result = asyncio.run(service.crawl_pages_parallel(urls))

    assert result.successful_pages == 6
    assert result.failed_pages == 0
    assert peak <= 2

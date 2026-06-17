"""Unit tests for :mod:`modules.knowledge.crawl4ai_service`."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from modules.knowledge.crawl4ai_service import Crawl4AIService
from modules.knowledge.exceptions import CrawlerAPIError, CrawlerConfigError
from modules.knowledge.schema import CrawlPageContent

pytestmark = pytest.mark.unit

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_SETTINGS_BASE = dict(
    CRAWL4AI_ENABLED=True,
    CRAWL4AI_API_URL="http://crawl4ai:11235",
    CRAWL4AI_API_TOKEN="",
    CRAWL4AI_BATCH_SIZE=5,
    CRAWL4AI_WORKERS=2,
    CRAWL4AI_TIMEOUT_SECONDS=30,
    FIRECRAWL_DEFAULT_CRAWL_LIMIT=20,
)


def _patch_settings(**overrides):
    cfg = {**_SETTINGS_BASE, **overrides}
    mock = MagicMock()
    for k, v in cfg.items():
        setattr(mock, k, v)
    return mock


def _make_crawl4ai_result(url: str, markdown: str = "# Page\n\nBody text.") -> dict:
    return {
        "url": url,
        "success": True,
        "markdown": markdown,
        "metadata": {"title": "Page", "sourceURL": url},
    }


def _sync_response(urls: list[str]) -> dict:
    """Inline (synchronous) response with no task_id."""
    return {"results": [_make_crawl4ai_result(u) for u in urls]}


def _async_response(task_id: str) -> dict:
    return {"task_id": task_id}


def _completed_task(urls: list[str]) -> dict:
    return {
        "status": "completed",
        "result": {"results": [_make_crawl4ai_result(u) for u in urls]},
    }


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def test_is_configured_requires_enabled_and_url():
    with patch("modules.knowledge.crawl4ai_service.settings") as s:
        s.CRAWL4AI_ENABLED = False
        s.CRAWL4AI_API_URL = "http://crawl4ai:11235"
        assert Crawl4AIService.is_configured() is False

        s.CRAWL4AI_ENABLED = True
        s.CRAWL4AI_API_URL = ""
        assert Crawl4AIService.is_configured() is False

        s.CRAWL4AI_API_URL = "http://crawl4ai:11235"
        assert Crawl4AIService.is_configured() is True


# ---------------------------------------------------------------------------
# Sitemap XML parsing
# ---------------------------------------------------------------------------


def test_parse_sitemap_xml_extracts_same_origin_urls():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    xml = """<?xml version="1.0"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://example.com/</loc></url>
      <url><loc>https://example.com/about</loc></url>
      <url><loc>https://other.com/page</loc></url>
    </urlset>"""
    urls = service._parse_sitemap_xml(xml, "https://example.com", limit=10)
    assert "https://example.com/" in urls
    assert "https://example.com/about" in urls
    assert "https://other.com/page" not in urls


def test_parse_sitemap_xml_respects_limit():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    locs = "\n".join(
        f"<url><loc>https://example.com/page-{i}</loc></url>" for i in range(20)
    )
    xml = f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>'
    urls = service._parse_sitemap_xml(xml, "https://example.com", limit=5)
    assert len(urls) == 5


def test_parse_sitemap_xml_deduplicates():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    xml = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://example.com/about</loc></url>
      <url><loc>https://example.com/about</loc></url>
    </urlset>"""
    urls = service._parse_sitemap_xml(xml, "https://example.com", limit=10)
    assert urls.count("https://example.com/about") == 1


def test_parse_sitemap_xml_returns_empty_on_bad_xml():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    urls = service._parse_sitemap_xml("not xml at all <<<", "https://example.com", 10)
    assert urls == []


# ---------------------------------------------------------------------------
# URL discovery — sitemap found
# ---------------------------------------------------------------------------


def test_discover_website_urls_uses_sitemap_when_found():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    sitemap_xml = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://example.com/</loc></url>
      <url><loc>https://example.com/about</loc></url>
    </urlset>"""

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.headers = {"content-type": "application/xml"}
    mock_response.text = sitemap_xml

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.get = AsyncMock(return_value=mock_response)

    with (
        patch("modules.knowledge.crawl4ai_service.settings", _patch_settings()),
        patch("modules.knowledge.crawl4ai_service.httpx.AsyncClient", return_value=mock_client),
    ):
        result = asyncio.run(service.discover_website_urls("https://example.com"))

    assert result.total_urls == 2
    assert "https://example.com/" in result.urls
    assert "https://example.com/about" in result.urls
    assert result.duration_ms >= 0


# ---------------------------------------------------------------------------
# URL discovery — sitemap missing, falls back to homepage crawl
# ---------------------------------------------------------------------------


def test_discover_website_urls_falls_back_to_homepage_when_no_sitemap():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")

    not_found = MagicMock()
    not_found.status_code = 404
    not_found.headers = {}

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.get = AsyncMock(return_value=not_found)

    homepage_md = (
        "# Home\n\n"
        "[About](/about) [Contact](https://example.com/contact) "
        "[External](https://other.com/x)"
    )
    homepage_page = [
        CrawlPageContent(
            source_url="https://example.com",
            title="Home",
            markdown=homepage_md,
            text="Home About Contact",
        )
    ]

    with (
        patch("modules.knowledge.crawl4ai_service.settings", _patch_settings()),
        patch("modules.knowledge.crawl4ai_service.httpx.AsyncClient", return_value=mock_client),
        patch.object(service, "_crawl_batch", AsyncMock(return_value=homepage_page)),
    ):
        result = asyncio.run(service.discover_website_urls("https://example.com", limit=10))

    assert "https://example.com" in result.urls
    assert "https://example.com/about" in result.urls
    assert "https://example.com/contact" in result.urls
    # External links from other.com should not appear
    assert not any("other.com" in u for u in result.urls)


# ---------------------------------------------------------------------------
# Internal link extraction
# ---------------------------------------------------------------------------


def test_extract_internal_links_handles_absolute_and_relative():
    links = Crawl4AIService._extract_internal_links(
        "See [About](/about) and [Blog](https://example.com/blog) "
        "and [Ext](https://other.com/x)",
        "https://example.com",
    )
    assert "https://example.com/about" in links
    assert "https://example.com/blog" in links
    assert not any("other.com" in u for u in links)


def test_extract_internal_links_deduplicates():
    links = Crawl4AIService._extract_internal_links(
        "[A](/about) [B](/about) [C](/contact)",
        "https://example.com",
    )
    assert links.count("https://example.com/about") == 1


# ---------------------------------------------------------------------------
# Parallel batch crawling
# ---------------------------------------------------------------------------


def test_crawl_pages_parallel_returns_empty_for_no_urls():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    with patch("modules.knowledge.crawl4ai_service.settings", _patch_settings()):
        result = asyncio.run(service.crawl_pages_parallel([]))
    assert result.successful_pages == 0
    assert result.failed_pages == 0
    assert result.pages == []


def test_crawl_pages_parallel_splits_into_batches():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    urls = [f"https://example.com/page-{i}" for i in range(7)]
    batches_seen: list[list[str]] = []

    async def _fake_batch(batch: list[str]) -> list[CrawlPageContent]:
        batches_seen.append(batch)
        return [
            CrawlPageContent(
                source_url=u,
                title="Page",
                markdown="# Page\n\nBody.",
                text="Body.",
            )
            for u in batch
        ]

    with patch("modules.knowledge.crawl4ai_service.settings", _patch_settings(CRAWL4AI_BATCH_SIZE=3)):
        with patch.object(service, "_crawl_batch", side_effect=_fake_batch):
            result = asyncio.run(service.crawl_pages_parallel(urls))

    # 7 urls / batch_size 3 → 3 batches (3 + 3 + 1)
    assert len(batches_seen) == 3
    assert result.successful_pages == 7
    assert result.failed_pages == 0


def test_crawl_pages_parallel_handles_batch_failure_gracefully():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    urls = [f"https://example.com/page-{i}" for i in range(4)]

    call_count = 0

    async def _fake_batch(batch: list[str]) -> list[CrawlPageContent]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise RuntimeError("network error")
        return [
            CrawlPageContent(
                source_url=u,
                title="Page",
                markdown="# Page\n\nBody.",
                text="Body.",
            )
            for u in batch
        ]

    with patch("modules.knowledge.crawl4ai_service.settings", _patch_settings(CRAWL4AI_BATCH_SIZE=2)):
        with patch.object(service, "_crawl_batch", side_effect=_fake_batch):
            result = asyncio.run(service.crawl_pages_parallel(urls))

    # First batch of 2 failed, second batch of 2 succeeded
    assert result.successful_pages == 2
    assert result.failed_pages == 2


def test_crawl_pages_parallel_respects_worker_limit():
    import threading
    import time

    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    urls = [f"https://example.com/page-{i}" for i in range(6)]
    active = 0
    peak = 0
    lock = threading.Lock()

    async def _slow_batch(batch: list[str]) -> list[CrawlPageContent]:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        await asyncio.sleep(0.05)
        with lock:
            active -= 1
        return [
            CrawlPageContent(
                source_url=u, title="P", markdown="# P\n\nBody.", text="Body."
            )
            for u in batch
        ]

    with patch(
        "modules.knowledge.crawl4ai_service.settings",
        _patch_settings(CRAWL4AI_BATCH_SIZE=1, CRAWL4AI_WORKERS=2),
    ):
        with patch.object(service, "_crawl_batch", side_effect=_slow_batch):
            result = asyncio.run(service.crawl_pages_parallel(urls))

    assert result.successful_pages == 6
    assert peak <= 2


def test_crawl_pages_parallel_deduplicates_urls():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    urls = ["https://example.com/a", "https://example.com/a", "https://example.com/b"]
    seen_batches: list[list[str]] = []

    async def _fake_batch(batch: list[str]) -> list[CrawlPageContent]:
        seen_batches.append(batch)
        return [
            CrawlPageContent(source_url=u, title="P", markdown="# P\nBody.", text="Body.")
            for u in batch
        ]

    with patch("modules.knowledge.crawl4ai_service.settings", _patch_settings(CRAWL4AI_BATCH_SIZE=10)):
        with patch.object(service, "_crawl_batch", side_effect=_fake_batch):
            result = asyncio.run(service.crawl_pages_parallel(urls))

    all_crawled = [u for batch in seen_batches for u in batch]
    assert all_crawled.count("https://example.com/a") == 1
    assert result.successful_pages == 2


# ---------------------------------------------------------------------------
# Crawl4AI REST API — sync inline response
# ---------------------------------------------------------------------------


def test_crawl_batch_handles_inline_sync_response():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    inline = _sync_response(["https://example.com/about"])

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = inline

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=mock_response)

    with (
        patch("modules.knowledge.crawl4ai_service.settings", _patch_settings()),
        patch("modules.knowledge.crawl4ai_service.httpx.AsyncClient", return_value=mock_client),
    ):
        pages = asyncio.run(service._crawl_batch(["https://example.com/about"]))

    assert len(pages) == 1
    assert pages[0].source_url == "https://example.com/about"
    assert pages[0].title == "Page"
    # Polling endpoint should NOT have been called
    mock_client.get.assert_not_called()


# ---------------------------------------------------------------------------
# Crawl4AI REST API — async task with polling
# ---------------------------------------------------------------------------


def test_crawl_batch_polls_until_completed():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    task_id = "task-abc-123"

    submit_resp = MagicMock()
    submit_resp.status_code = 202
    submit_resp.json.return_value = _async_response(task_id)

    pending_resp = MagicMock()
    pending_resp.status_code = 200
    pending_resp.json.return_value = {"status": "processing"}

    done_resp = MagicMock()
    done_resp.status_code = 200
    done_resp.json.return_value = _completed_task(["https://example.com/pricing"])

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=submit_resp)
    mock_client.get = AsyncMock(side_effect=[pending_resp, done_resp])

    with (
        patch("modules.knowledge.crawl4ai_service.settings", _patch_settings()),
        patch("modules.knowledge.crawl4ai_service.httpx.AsyncClient", return_value=mock_client),
        patch("modules.knowledge.crawl4ai_service.asyncio.sleep", AsyncMock()),
    ):
        pages = asyncio.run(service._crawl_batch(["https://example.com/pricing"]))

    assert len(pages) == 1
    assert pages[0].source_url == "https://example.com/pricing"
    assert mock_client.get.call_count == 2


def test_crawl_batch_raises_on_failed_task():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    task_id = "task-fail-999"

    submit_resp = MagicMock()
    submit_resp.status_code = 202
    submit_resp.json.return_value = _async_response(task_id)

    failed_resp = MagicMock()
    failed_resp.status_code = 200
    failed_resp.json.return_value = {"status": "failed", "error": "headless crash"}

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=submit_resp)
    mock_client.get = AsyncMock(return_value=failed_resp)

    with (
        patch("modules.knowledge.crawl4ai_service.settings", _patch_settings()),
        patch("modules.knowledge.crawl4ai_service.httpx.AsyncClient", return_value=mock_client),
        patch("modules.knowledge.crawl4ai_service.asyncio.sleep", AsyncMock()),
        pytest.raises(CrawlerAPIError, match="headless crash"),
    ):
        asyncio.run(service._crawl_batch(["https://example.com/"]))


def test_crawl_batch_raises_on_http_error():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")

    bad_resp = MagicMock()
    bad_resp.status_code = 503
    bad_resp.text = "Service Unavailable"

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=bad_resp)

    with (
        patch("modules.knowledge.crawl4ai_service.settings", _patch_settings()),
        patch("modules.knowledge.crawl4ai_service.httpx.AsyncClient", return_value=mock_client),
        pytest.raises(CrawlerAPIError, match="HTTP 503"),
    ):
        asyncio.run(service._crawl_batch(["https://example.com/"]))


def test_crawl_batch_raises_config_error_when_url_empty():
    # Service must be constructed inside the patch so __init__ reads the mocked settings
    with (
        patch("modules.knowledge.crawl4ai_service.settings", _patch_settings(CRAWL4AI_API_URL="")),
        pytest.raises(CrawlerConfigError),
    ):
        service = Crawl4AIService()  # api_url resolves to "" from mocked settings
        asyncio.run(service._crawl_batch(["https://example.com/"]))


# ---------------------------------------------------------------------------
# Result parsing
# ---------------------------------------------------------------------------


def test_parse_results_skips_failed_items():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    data = {
        "results": [
            {"url": "https://example.com/ok", "success": True, "markdown": "# OK\n\nBody.", "metadata": {}},
            {"url": "https://example.com/fail", "success": False, "markdown": "# Fail", "metadata": {}},
        ]
    }
    pages = service._parse_results(data)
    assert len(pages) == 1
    assert pages[0].source_url == "https://example.com/ok"


def test_parse_results_skips_items_without_markdown():
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    data = {
        "results": [
            {"url": "https://example.com/empty", "success": True, "markdown": "   ", "metadata": {}},
            {"url": "https://example.com/good", "success": True, "markdown": "# Good\n\nContent.", "metadata": {}},
        ]
    }
    pages = service._parse_results(data)
    assert len(pages) == 1
    assert pages[0].source_url == "https://example.com/good"


def test_parse_results_handles_v05_markdown_dict():
    """Crawl4AI v0.5 returns markdown as {fit_markdown: ..., raw_markdown: ...}."""
    service = Crawl4AIService(api_url="http://crawl4ai:11235")
    data = {
        "results": [
            {
                "url": "https://example.com/",
                "success": True,
                "markdown": {
                    "fit_markdown": "# Clean\n\nFit content.",
                    "raw_markdown": "# Clean\n\nRaw content with nav.",
                },
                "metadata": {"title": "Home"},
            }
        ]
    }
    pages = service._parse_results(data)
    assert len(pages) == 1
    assert "Fit content" in pages[0].markdown


def test_extract_markdown_prefers_fit_over_raw():
    item = {
        "markdown": {
            "fit_markdown": "fit content",
            "raw_markdown": "raw content",
        }
    }
    assert Crawl4AIService._extract_markdown(item) == "fit content"


# ---------------------------------------------------------------------------
# Markdown to text
# ---------------------------------------------------------------------------


def test_markdown_to_text_strips_formatting():
    md = "# Title\n\nHello [world](https://example.com).\n\n- item one\n\n**bold** text"
    text = Crawl4AIService._markdown_to_text(md)
    assert "Title" in text
    assert "Hello world" in text
    assert "item one" in text
    assert "bold text" in text
    assert "[" not in text
    assert "**" not in text

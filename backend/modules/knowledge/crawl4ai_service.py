"""Website crawling via Crawl4AI Docker service for the Company Knowledge Base.

Discovers URLs from sitemap.xml (with HTML fallback), then scrapes pages in
parallel batches through the Crawl4AI REST API running in a local Docker
container — no external API cost, no rate limits.
"""

from __future__ import annotations

import asyncio
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

import httpx

from common.logging import get_logger
from config.settings import settings
from modules.knowledge.exceptions import CrawlerAPIError, CrawlerConfigError
from modules.knowledge.schema import (
    CrawlPageContent,
    ParallelCrawlResult,
    WebsiteDiscoveryResult,
)

log = get_logger("knowledge.crawl4ai")

_SITEMAP_PATHS = ["/sitemap.xml", "/sitemap_index.xml", "/sitemaps/sitemap.xml"]
# Both plain and namespace-qualified <loc> tags
_LOC_SUFFIXES = ("loc", "}loc")


class Crawl4AIService:
    """Crawl websites via a local Crawl4AI Docker service."""

    def __init__(self, *, api_url: str | None = None) -> None:
        self._api_url = (api_url or settings.CRAWL4AI_API_URL).rstrip("/")

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @staticmethod
    def is_configured() -> bool:
        return bool(
            settings.CRAWL4AI_ENABLED and (settings.CRAWL4AI_API_URL or "").strip()
        )

    # ------------------------------------------------------------------
    # URL Discovery
    # ------------------------------------------------------------------

    async def discover_website_urls(
        self,
        website_url: str,
        *,
        limit: int | None = None,
    ) -> WebsiteDiscoveryResult:
        """Discover website URLs via sitemap.xml, falling back to homepage link extraction."""
        page_limit = limit if limit is not None else settings.FIRECRAWL_DEFAULT_CRAWL_LIMIT
        started = time.perf_counter()

        urls = await self._discover_urls(website_url, page_limit)
        duration_ms = int((time.perf_counter() - started) * 1000)

        log.info(
            "knowledge.crawl4ai.discovery_complete",
            website_url=website_url,
            total_urls=len(urls),
            duration_ms=duration_ms,
        )

        return WebsiteDiscoveryResult(
            website_url=website_url,
            urls=urls,
            total_urls=len(urls),
            duration_ms=duration_ms,
        )

    async def _discover_urls(self, root_url: str, limit: int) -> list[str]:
        urls = await self._fetch_sitemap_urls(root_url, limit)
        if urls:
            return urls
        log.info(
            "knowledge.crawl4ai.sitemap_not_found_fallback_to_homepage",
            root_url=root_url,
        )
        return await self._extract_homepage_links(root_url, limit)

    async def _fetch_sitemap_urls(self, root_url: str, limit: int) -> list[str]:
        parsed = urlparse(root_url)
        base = f"{parsed.scheme}://{parsed.netloc}"

        async with httpx.AsyncClient(follow_redirects=True, timeout=15.0) as client:
            for path in _SITEMAP_PATHS:
                try:
                    response = await client.get(f"{base}{path}")
                    if response.status_code != 200:
                        continue
                    ct = response.headers.get("content-type", "")
                    if "xml" not in ct and "text" not in ct:
                        continue
                    urls = self._parse_sitemap_xml(response.text, base, limit)
                    if urls:
                        log.info(
                            "knowledge.crawl4ai.sitemap_found",
                            path=path,
                            url_count=len(urls),
                        )
                        return urls
                except Exception:
                    log.exception(
                        "knowledge.crawl4ai.sitemap_fetch_error",
                        sitemap_url=f"{base}{path}",
                    )
        return []

    def _parse_sitemap_xml(self, content: str, base_url: str, limit: int) -> list[str]:
        try:
            root = ET.fromstring(content)
        except ET.ParseError:
            return []

        urls: list[str] = []
        seen: set[str] = set()
        for elem in root.iter():
            tag = elem.tag.lower()
            if not any(tag.endswith(s) for s in _LOC_SUFFIXES):
                continue
            val = (elem.text or "").strip()
            if not val or val in seen:
                continue
            if not self._same_origin(val, base_url):
                continue
            seen.add(val)
            urls.append(val)
            if len(urls) >= limit:
                break
        return urls

    async def _extract_homepage_links(self, root_url: str, limit: int) -> list[str]:
        """Crawl the homepage via Crawl4AI and pull internal links from the result."""
        try:
            pages = await self._crawl_batch([root_url])
        except Exception:
            log.exception(
                "knowledge.crawl4ai.homepage_crawl_failed",
                root_url=root_url,
            )
            return [root_url]

        if not pages:
            return [root_url]

        # Crawl4AI result carries internal links directly; fall back to markdown parsing
        raw_page = pages[0]
        links = self._extract_internal_links(raw_page.markdown, root_url)
        all_urls = list(dict.fromkeys([root_url] + links))
        return all_urls[:limit]

    # ------------------------------------------------------------------
    # Parallel Batch Crawling
    # ------------------------------------------------------------------

    async def crawl_pages_parallel(
        self,
        page_urls: list[str],
        *,
        workers: int | None = None,
        batch_size: int | None = None,
    ) -> ParallelCrawlResult:
        """Crawl URLs in parallel batches via the Crawl4AI Docker service."""
        unique_urls = list(dict.fromkeys(u.strip() for u in page_urls if u.strip()))
        if not unique_urls:
            return ParallelCrawlResult(
                pages=[],
                successful_pages=0,
                failed_pages=0,
                crawl_duration_ms=0,
            )

        bs = max(1, batch_size if batch_size is not None else settings.CRAWL4AI_BATCH_SIZE)
        wk = max(1, workers if workers is not None else settings.CRAWL4AI_WORKERS)
        batches = [unique_urls[i : i + bs] for i in range(0, len(unique_urls), bs)]
        started = time.perf_counter()

        log.info(
            "knowledge.crawl4ai.parallel_crawl_start",
            total_urls=len(unique_urls),
            total_batches=len(batches),
            batch_size=bs,
            workers=wk,
        )

        semaphore = asyncio.Semaphore(wk)

        async def _safe_batch(batch: list[str]) -> list[CrawlPageContent]:
            async with semaphore:
                try:
                    return await self._crawl_batch(batch)
                except Exception:
                    log.exception(
                        "knowledge.crawl4ai.batch_failed",
                        batch_url_count=len(batch),
                        first_url=batch[0] if batch else "",
                    )
                    return []

        outcomes = await asyncio.gather(*(_safe_batch(b) for b in batches))
        pages = [page for batch_result in outcomes for page in batch_result]
        crawl_duration_ms = int((time.perf_counter() - started) * 1000)
        failed = len(unique_urls) - len(pages)

        log.info(
            "knowledge.crawl4ai.parallel_crawl_complete",
            total_urls=len(unique_urls),
            successful_pages=len(pages),
            failed_pages=failed,
            crawl_duration_ms=crawl_duration_ms,
        )

        return ParallelCrawlResult(
            pages=pages,
            successful_pages=len(pages),
            failed_pages=failed,
            crawl_duration_ms=crawl_duration_ms,
        )

    # ------------------------------------------------------------------
    # Crawl4AI REST API
    # ------------------------------------------------------------------

    async def _crawl_batch(self, urls: list[str]) -> list[CrawlPageContent]:
        """Submit a URL batch to Crawl4AI and return parsed page content."""
        if not self._api_url:
            raise CrawlerConfigError("CRAWL4AI_API_URL is not configured")

        token = (settings.CRAWL4AI_API_TOKEN or "").strip()
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        payload: dict = {
            "urls": urls,
            "browser_config": {
                "headless": True,
                "java_script_enabled": True,
            },
            "crawler_config": {
                "word_count_threshold": 10,
                "remove_overlay_elements": True,
                "exclude_social_media_links": True,
            },
        }

        timeout = httpx.Timeout(settings.CRAWL4AI_TIMEOUT_SECONDS)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{self._api_url}/crawl",
                json=payload,
                headers=headers,
            )
            if response.status_code not in (200, 201, 202):
                raise CrawlerAPIError(
                    f"Crawl4AI /crawl returned HTTP {response.status_code}: "
                    f"{response.text[:300]}"
                )

            data = response.json()
            task_id = data.get("task_id") or data.get("id")

            # Synchronous response — result inline, no polling needed
            if not task_id:
                return self._parse_results(data)

            return await self._poll_task(client, task_id, headers)

    async def _poll_task(
        self,
        client: httpx.AsyncClient,
        task_id: str,
        headers: dict[str, str],
    ) -> list[CrawlPageContent]:
        """Poll GET /task/{task_id} until completed or timed out."""
        deadline = time.monotonic() + settings.CRAWL4AI_TIMEOUT_SECONDS
        interval = 1.5

        while time.monotonic() < deadline:
            await asyncio.sleep(interval)
            resp = await client.get(
                f"{self._api_url}/task/{task_id}",
                headers=headers,
            )
            if resp.status_code != 200:
                raise CrawlerAPIError(
                    f"Crawl4AI task poll returned HTTP {resp.status_code}"
                )

            data = resp.json()
            status = (data.get("status") or "").lower()

            if status == "completed":
                result = data.get("result") or data
                return self._parse_results(result)

            if status == "failed":
                raise CrawlerAPIError(
                    f"Crawl4AI task {task_id} failed: "
                    f"{data.get('error') or 'unknown error'}"
                )

            # Back off gradually, cap at 5 s
            interval = min(interval * 1.4, 5.0)

        raise CrawlerAPIError(
            f"Crawl4AI task {task_id} timed out after "
            f"{settings.CRAWL4AI_TIMEOUT_SECONDS}s"
        )

    def _parse_results(self, data: dict) -> list[CrawlPageContent]:
        raw = data.get("results") or []
        if isinstance(raw, dict):
            raw = [raw]

        pages: list[CrawlPageContent] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            if not item.get("success", True):
                continue
            url = (item.get("url") or item.get("source_url") or "").strip()
            markdown = self._extract_markdown(item).strip()
            if not url or not markdown:
                continue

            metadata = item.get("metadata") or {}
            title = (
                metadata.get("title")
                or metadata.get("ogTitle")
                or url
                or "Untitled page"
            )
            pages.append(
                CrawlPageContent(
                    source_url=url,
                    title=str(title).strip()[:255],
                    markdown=markdown,
                    text=self._markdown_to_text(markdown),
                    metadata=metadata,
                )
            )
        return pages

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_markdown(item: dict) -> str:
        """Handle both v0.4 (string) and v0.5 (dict with fit_markdown) formats."""
        md = item.get("markdown")
        if isinstance(md, str):
            return md
        if isinstance(md, dict):
            return md.get("fit_markdown") or md.get("raw_markdown") or ""
        return item.get("cleaned_html") or ""

    @staticmethod
    def _same_origin(url: str, base_url: str) -> bool:
        try:
            return urlparse(url).netloc == urlparse(base_url).netloc
        except Exception:
            return False

    @staticmethod
    def _extract_internal_links(markdown: str, root_url: str) -> list[str]:
        """Pull internal links from markdown link syntax."""
        base = urlparse(root_url)
        base_origin = f"{base.scheme}://{base.netloc}"
        seen: set[str] = set()
        links: list[str] = []

        for match in re.finditer(r'\[([^\]]*)\]\(([^)\s]+)', markdown):
            raw = match.group(2).strip()
            if raw.startswith("http"):
                if urlparse(raw).netloc == base.netloc and raw not in seen:
                    seen.add(raw)
                    links.append(raw)
            elif raw.startswith("/"):
                full = f"{base_origin}{raw}"
                if full not in seen:
                    seen.add(full)
                    links.append(full)
        return links

    @staticmethod
    def _markdown_to_text(markdown: str) -> str:
        """Strip markdown formatting to plain text."""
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

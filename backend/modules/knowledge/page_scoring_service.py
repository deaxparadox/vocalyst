"""Heuristic URL scoring for company knowledge website ingestion."""

from __future__ import annotations

import re
from urllib.parse import unquote, urlparse

from config.settings import settings
from modules.knowledge.schema import PageScoreResult, UrlSelectionResult

HIGH_PRIORITY_KEYWORDS: tuple[str, ...] = (
    "about",
    "services",
    "products",
    "solutions",
    "pricing",
    "faq",
    "docs",
)
LOW_PRIORITY_KEYWORDS: tuple[str, ...] = ("news", "events")
IGNORE_KEYWORDS: tuple[str, ...] = ("blog", "careers", "privacy", "terms", "login", "signup")

SCORE_HIGH = 1.0
SCORE_LOW = 0.25
SCORE_IGNORE = 0.0
SCORE_DEFAULT = 0.5

# Backward-compatible alias; prefer settings.KNOWLEDGE_MAX_INDEXED_PAGES.
SELECTED_URL_LIMIT = 50

_SEGMENT_SPLIT = re.compile(r"[-_]+")


class PageScoringService:
    """Score discovered page URLs by path keyword heuristics."""

    def score_url(self, url: str) -> PageScoreResult:
        """Return a priority score and human-readable reason for ``url``."""

        normalized_url = url.strip()
        if not normalized_url:
            raise ValueError("url is required")

        path = self._extract_path(normalized_url)

        for keyword in IGNORE_KEYWORDS:
            if self._path_matches_keyword(path, keyword):
                return PageScoreResult(
                    url=normalized_url,
                    score=SCORE_IGNORE,
                    reason=f"ignored: {keyword}",
                )

        for keyword in HIGH_PRIORITY_KEYWORDS:
            if self._path_matches_keyword(path, keyword):
                return PageScoreResult(
                    url=normalized_url,
                    score=SCORE_HIGH,
                    reason=f"high priority: {keyword}",
                )

        for keyword in LOW_PRIORITY_KEYWORDS:
            if self._path_matches_keyword(path, keyword):
                return PageScoreResult(
                    url=normalized_url,
                    score=SCORE_LOW,
                    reason=f"low priority: {keyword}",
                )

        return PageScoreResult(
            url=normalized_url,
            score=SCORE_DEFAULT,
            reason="no priority keyword matched",
        )

    def select_urls(
        self,
        urls: list[str],
        *,
        limit: int | None = None,
    ) -> UrlSelectionResult:
        """Score, drop ignored URLs, sort by score, and keep the top ``limit``."""

        page_limit = limit if limit is not None else settings.KNOWLEDGE_MAX_INDEXED_PAGES
        unique_urls = list(dict.fromkeys(url.strip() for url in urls if url and url.strip()))
        discovered_count = len(unique_urls)

        scored = [self.score_url(url) for url in unique_urls]
        retained = [result for result in scored if result.score != SCORE_IGNORE]
        retained.sort(key=lambda result: (-result.score, result.url))

        selected_urls = [result.url for result in retained[:page_limit]]
        filtered_count = discovered_count - len(selected_urls)

        return UrlSelectionResult(
            discovered_count=discovered_count,
            filtered_count=filtered_count,
            selected_urls=selected_urls,
        )

    @staticmethod
    def _extract_path(url: str) -> str:
        parsed = urlparse(url)
        if parsed.scheme or parsed.netloc:
            path = parsed.path or "/"
        else:
            path = url.split("?", 1)[0].split("#", 1)[0]
        return unquote(path).lower()

    @staticmethod
    def _path_matches_keyword(path: str, keyword: str) -> bool:
        keyword = keyword.lower()
        for segment in (seg for seg in path.split("/") if seg):
            if segment == keyword:
                return True
            if segment.startswith(f"{keyword}-") or segment.startswith(f"{keyword}_"):
                return True
            if segment.endswith(f"-{keyword}") or segment.endswith(f"_{keyword}"):
                return True
            if keyword in _SEGMENT_SPLIT.split(segment):
                return True
        return False

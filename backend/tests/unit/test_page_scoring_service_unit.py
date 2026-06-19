"""Unit tests for :mod:`modules.knowledge.page_scoring_service`."""

from __future__ import annotations

import pytest
from unittest.mock import patch

from modules.knowledge.page_scoring_service import (
    SCORE_DEFAULT,
    SCORE_HIGH,
    SCORE_IGNORE,
    SCORE_LOW,
    PageScoringService,
)


pytestmark = pytest.mark.unit


@pytest.fixture
def scorer() -> PageScoringService:
    return PageScoringService()


@pytest.mark.parametrize(
    ("url", "keyword"),
    [
        ("https://example.com/about", "about"),
        ("https://example.com/about-us", "about"),
        ("https://example.com/company/about", "about"),
        ("https://example.com/services", "services"),
        ("https://example.com/our-services", "services"),
        ("https://example.com/products/widget", "products"),
        ("https://example.com/solutions/enterprise", "solutions"),
        ("https://example.com/pricing", "pricing"),
        ("https://example.com/pricing-plans", "pricing"),
        ("https://example.com/faq", "faq"),
        ("https://example.com/support/faq", "faq"),
        ("https://example.com/docs", "docs"),
        ("https://example.com/api-docs", "docs"),
    ],
)
def test_score_url_high_priority(scorer: PageScoringService, url: str, keyword: str):
    result = scorer.score_url(url)

    assert result.url == url
    assert result.score == SCORE_HIGH
    assert result.reason == f"high priority: {keyword}"


@pytest.mark.parametrize(
    ("url", "keyword"),
    [
        ("https://example.com/company-news", "news"),
        ("https://example.com/news/announcement", "news"),
        ("https://example.com/events", "events"),
        ("https://example.com/upcoming-events", "events"),
    ],
)
def test_score_url_low_priority(scorer: PageScoringService, url: str, keyword: str):
    result = scorer.score_url(url)

    assert result.score == SCORE_LOW
    assert result.reason == f"low priority: {keyword}"


@pytest.mark.parametrize(
    ("url", "keyword"),
    [
        ("https://example.com/blog", "blog"),
        ("https://example.com/blog/2024/launch", "blog"),
        ("https://example.com/careers", "careers"),
        ("https://example.com/company/careers", "careers"),
        ("https://example.com/privacy", "privacy"),
        ("https://example.com/privacy-policy", "privacy"),
        ("https://example.com/terms", "terms"),
        ("https://example.com/terms-of-service", "terms"),
        ("https://example.com/login", "login"),
        ("https://example.com/user/login", "login"),
        ("https://example.com/signup", "signup"),
        ("https://example.com/account/signup", "signup"),
    ],
)
def test_score_url_ignored(scorer: PageScoringService, url: str, keyword: str):
    result = scorer.score_url(url)

    assert result.score == SCORE_IGNORE
    assert result.reason == f"ignored: {keyword}"


def test_score_url_default_when_no_keyword_matches(scorer: PageScoringService):
    result = scorer.score_url("https://example.com/contact")

    assert result.score == SCORE_DEFAULT
    assert result.reason == "no priority keyword matched"


def test_score_url_ignores_query_and_fragment(scorer: PageScoringService):
    result = scorer.score_url(
        "https://example.com/about?ref=home&utm_source=email#team"
    )

    assert result.score == SCORE_HIGH
    assert result.reason == "high priority: about"


def test_score_url_ignore_takes_precedence_over_high(scorer: PageScoringService):
    result = scorer.score_url("https://example.com/login/about")

    assert result.score == SCORE_IGNORE
    assert result.reason == "ignored: login"


def test_score_url_handles_bare_path(scorer: PageScoringService):
    result = scorer.score_url("/pricing")

    assert result.score == SCORE_HIGH
    assert result.reason == "high priority: pricing"


def test_score_url_requires_non_blank_input(scorer: PageScoringService):
    with pytest.raises(ValueError, match="url is required"):
        scorer.score_url("   ")


def test_select_urls_removes_ignored_and_sorts_by_score(scorer: PageScoringService):
    urls = [
        "https://example.com/blog/post",
        "https://example.com/about",
        "https://example.com/privacy",
        "https://example.com/contact",
        "https://example.com/pricing",
    ]

    result = scorer.select_urls(urls)

    # blog and privacy are both IGNORE; contact gets SCORE_DEFAULT
    assert result.discovered_count == 5
    assert result.filtered_count == 2
    assert result.selected_count == 3
    assert result.selected_urls == [
        "https://example.com/about",
        "https://example.com/pricing",
        "https://example.com/contact",
    ]


def test_select_urls_keeps_only_top_limit(scorer: PageScoringService):
    urls = [f"https://example.com/page-{index}" for index in range(60)]

    result = scorer.select_urls(urls, limit=50)

    assert result.discovered_count == 60
    assert result.selected_count == 50
    assert result.filtered_count == 10


def test_select_urls_uses_knowledge_max_indexed_pages_setting(scorer: PageScoringService):
    urls = [f"https://example.com/page-{index}" for index in range(20)]

    with patch("modules.knowledge.page_scoring_service.settings") as settings:
        settings.KNOWLEDGE_MAX_INDEXED_PAGES = 8
        result = scorer.select_urls(urls)

    assert result.selected_count == 8


def test_select_urls_deduplicates_input(scorer: PageScoringService):
    urls = [
        "https://example.com/about",
        "https://example.com/about",
        "https://example.com/pricing",
    ]

    result = scorer.select_urls(urls)

    assert result.discovered_count == 2
    assert result.selected_urls == [
        "https://example.com/about",
        "https://example.com/pricing",
    ]

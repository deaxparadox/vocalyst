"""Unit tests for knowledge URL validation (SSRF mitigation)."""

from __future__ import annotations

import pytest

from modules.knowledge.exceptions import CrawlerValidationError
from modules.knowledge.url_validation import validate_public_website_url

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/docs",
        "http://127.0.0.1/",
        "http://10.0.0.1/pricing",
        "http://169.254.169.254/latest/meta-data",
        "http://backend/internal",
    ],
)
def test_validate_public_website_url_rejects_non_public_hosts(url: str):
    with pytest.raises(CrawlerValidationError):
        validate_public_website_url(url)


def test_validate_public_website_url_allows_public_host():
    validate_public_website_url("https://example.com/docs")

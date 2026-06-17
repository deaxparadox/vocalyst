"""Unit tests for knowledge API response sanitization."""

from __future__ import annotations

import pytest

from modules.knowledge.api_sanitize import sanitize_extra_data_for_api

pytestmark = pytest.mark.unit


def test_sanitize_extra_data_strips_internal_fields():
    raw = {
        "root_url": "https://example.com",
        "storage_key": "knowledge/org/id/file.pdf",
        "last_error": "Firecrawl API error: secret details",
        "filename": "file.pdf",
    }
    sanitized = sanitize_extra_data_for_api(raw)
    assert sanitized == {
        "root_url": "https://example.com",
        "filename": "file.pdf",
    }

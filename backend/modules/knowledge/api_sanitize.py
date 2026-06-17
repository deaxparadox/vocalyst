"""Sanitize knowledge API responses (strip internal metadata)."""

from __future__ import annotations

from typing import Any

_API_EXTRA_KEYS = frozenset(
    {
        "root_url",
        "crawl_limit",
        "filename",
        "title",
        "mime_type",
    }
)


def sanitize_extra_data_for_api(extra_data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return client-safe ``extra_data`` without internal paths or raw errors."""

    if not extra_data:
        return extra_data
    return {
        key: value
        for key, value in extra_data.items()
        if key in _API_EXTRA_KEYS and value is not None
    }

"""Unit tests for Company Knowledge settings validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from config.settings import Settings


pytestmark = pytest.mark.unit


def _settings(**overrides) -> Settings:
    defaults = {
        "DATABASE_URL": "postgresql://u:p@localhost/db",
        "REDIS_URL": "redis://localhost:6379/0",
        "JWT_SECRET": "x" * 32,
        "JWT_EXPIRE_MINUTES": 60,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_knowledge_settings_defaults_are_valid():
    settings = _settings()

    assert settings.KNOWLEDGE_MAX_INDEXED_PAGES == 50
    assert settings.KNOWLEDGE_PARALLEL_CRAWL_WORKERS == 10


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("KNOWLEDGE_MAX_INDEXED_PAGES", 0),
        ("KNOWLEDGE_MAX_INDEXED_PAGES", -1),
        ("KNOWLEDGE_MAX_INDEXED_PAGES", 1001),
        ("KNOWLEDGE_PARALLEL_CRAWL_WORKERS", 0),
        ("KNOWLEDGE_PARALLEL_CRAWL_WORKERS", -5),
        ("KNOWLEDGE_PARALLEL_CRAWL_WORKERS", 101),
    ],
)
def test_knowledge_settings_reject_invalid_values(field: str, value: int):
    with pytest.raises(ValidationError):
        _settings(**{field: value})


@pytest.mark.parametrize(
    ("max_indexed_pages", "parallel_workers"),
    [(1, 1), (50, 10), (1000, 100)],
)
def test_knowledge_settings_accept_valid_ranges(
    max_indexed_pages: int,
    parallel_workers: int,
):
    settings = _settings(
        KNOWLEDGE_MAX_INDEXED_PAGES=max_indexed_pages,
        KNOWLEDGE_PARALLEL_CRAWL_WORKERS=parallel_workers,
    )

    assert settings.KNOWLEDGE_MAX_INDEXED_PAGES == max_indexed_pages
    assert settings.KNOWLEDGE_PARALLEL_CRAWL_WORKERS == parallel_workers

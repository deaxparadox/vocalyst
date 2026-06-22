"""BUSINESS_DEFAULT_TIMEZONE is required and must be a real IANA zone.

Rule 4 (fail fast): a booking product with no configured business timezone is a
misconfiguration that must fail at startup, not silently become UTC and surface
as a 5:30 AM booking days later (spec §3.4 / §4).
"""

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
        "BUSINESS_DEFAULT_TIMEZONE": "Asia/Kolkata",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_valid_iana_timezone_accepted():
    settings = _settings(BUSINESS_DEFAULT_TIMEZONE="America/New_York")
    assert settings.BUSINESS_DEFAULT_TIMEZONE == "America/New_York"


@pytest.mark.parametrize("bad", ["Mars/Phobos", "not-a-zone", "", "UTC+5"])
def test_invalid_timezone_rejected_at_startup(bad: str):
    with pytest.raises(ValidationError):
        _settings(BUSINESS_DEFAULT_TIMEZONE=bad)

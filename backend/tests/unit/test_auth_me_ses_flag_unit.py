"""Unit tests for the SES_ENABLED flag exposed via GET /auth/me.

This is a frontend-only visibility switch: the backend routes, database,
and business logic are unaffected by its value either way. These tests
only verify that /auth/me faithfully reflects config.settings.SES_ENABLED.
"""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest

from modules.auth.router import me as get_me

pytestmark = pytest.mark.unit


def _user():
    user = MagicMock()
    user.id = uuid.uuid4()
    user.full_name = "Alex"
    user.email = "alex@example.com"
    return user


async def test_me_reflects_ses_enabled_true():
    db = MagicMock()
    payload = {"sub": str(uuid.uuid4())}

    with (
        patch("modules.auth.router.AuthRepository.get_user_by_id", return_value=_user()),
        patch("modules.auth.router.settings.SES_ENABLED", True),
    ):
        result = await get_me(payload=payload, db=db)

    assert result["ses_enabled"] is True


async def test_me_reflects_ses_enabled_false():
    db = MagicMock()
    payload = {"sub": str(uuid.uuid4())}

    with (
        patch("modules.auth.router.AuthRepository.get_user_by_id", return_value=_user()),
        patch("modules.auth.router.settings.SES_ENABLED", False),
    ):
        result = await get_me(payload=payload, db=db)

    assert result["ses_enabled"] is False


async def test_me_defaults_to_true_when_unset():
    """SES_ENABLED must default True so existing deployments that never set
    the env var see no behavior change."""
    from config.settings import Settings

    assert Settings.model_fields["SES_ENABLED"].default is True

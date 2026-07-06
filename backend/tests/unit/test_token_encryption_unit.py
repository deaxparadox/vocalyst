"""Unit tests for Fernet token encryption and its key validation."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from modules.calendar.encryption import decrypt_token, encrypt_token
from modules.calendar.exceptions import CalendarError


def test_encrypt_decrypt_round_trip(monkeypatch):
    monkeypatch.setattr(
        "modules.calendar.encryption.settings.TOKEN_ENCRYPTION_KEY",
        Fernet.generate_key().decode(),
    )
    plain = "ya29.sample-access-token"

    cipher = encrypt_token(plain)

    assert cipher != plain
    assert decrypt_token(cipher) == plain


def test_missing_key_raises_clear_error(monkeypatch):
    monkeypatch.setattr(
        "modules.calendar.encryption.settings.TOKEN_ENCRYPTION_KEY", ""
    )

    with pytest.raises(CalendarError, match="not set"):
        encrypt_token("token")


def test_invalid_key_format_raises_clear_error(monkeypatch):
    monkeypatch.setattr(
        "modules.calendar.encryption.settings.TOKEN_ENCRYPTION_KEY", "not-a-valid-key"
    )

    with pytest.raises(CalendarError, match="not a valid Fernet key"):
        encrypt_token("token")

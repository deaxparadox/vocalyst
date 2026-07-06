"""Unit tests for signed OAuth state tokens."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from jose import jwt

from common.security.oauth_state import sign_oauth_state, verify_oauth_state
from config.settings import settings


def test_sign_and_verify_round_trip():
    user_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())

    state = sign_oauth_state(user_id, org_id)
    got_user_id, got_org_id = verify_oauth_state(state)

    assert got_user_id == user_id
    assert got_org_id == org_id


def test_verify_rejects_garbage_state():
    with pytest.raises(ValueError):
        verify_oauth_state("not-a-real-token")


def test_verify_rejects_non_string_state():
    """A router passing a malformed value must get ValueError, never a raw
    AttributeError/TypeError that would bypass its `except ValueError`."""
    for bad_state in (None, 12345, [], {}):
        with pytest.raises(ValueError):
            verify_oauth_state(bad_state)


def test_verify_rejects_tampered_signature():
    state = sign_oauth_state("user-1", "org-1")
    tampered = state[:-4] + "abcd"

    with pytest.raises(ValueError):
        verify_oauth_state(tampered)


def test_verify_rejects_wrong_purpose():
    payload = {
        "sub": "user-1",
        "org_id": "org-1",
        "purpose": "something_else",
        "exp": datetime.utcnow() + timedelta(minutes=5),
    }
    state = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)

    with pytest.raises(ValueError, match="purpose"):
        verify_oauth_state(state)


def test_verify_rejects_expired_state():
    payload = {
        "sub": "user-1",
        "org_id": "org-1",
        "purpose": "gmail_oauth_state",
        "exp": datetime.utcnow() - timedelta(minutes=1),
    }
    state = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)

    with pytest.raises(ValueError):
        verify_oauth_state(state)


def test_signed_state_has_no_sub_claim():
    """A leaked state token must not be usable as a bearer credential.

    common.security.dependencies.get_current_user accepts any
    JWT_SECRET-signed token that isn't type="refresh" and returns its raw
    payload; every caller of it keys identity off payload["sub"]. If this
    token used "sub" for the user id, a captured state value would decode
    as a valid — if org-context-free — access token anywhere gated only by
    get_current_user (e.g. /auth/me). It must not carry that claim.
    """
    state = sign_oauth_state("user-1", "org-1")
    payload = jwt.decode(state, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])

    assert "sub" not in payload
    assert payload["uid"] == "user-1"
    assert payload.get("type") != "refresh"  # would need to also dodge this check


def test_verify_rejects_missing_claims():
    payload = {
        "purpose": "gmail_oauth_state",
        "exp": datetime.utcnow() + timedelta(minutes=5),
    }
    state = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)

    with pytest.raises(ValueError, match="missing"):
        verify_oauth_state(state)


def test_sign_and_verify_round_trip_for_a_named_provider():
    user_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())

    state = sign_oauth_state(user_id, org_id, provider="microsoft")
    got_user_id, got_org_id = verify_oauth_state(state, provider="microsoft")

    assert got_user_id == user_id
    assert got_org_id == org_id


def test_state_signed_for_one_provider_is_rejected_for_another():
    """A state minted for Gmail's flow must not be redeemable at Microsoft's
    callback, and vice versa — each provider has its own callback route."""
    state = sign_oauth_state("user-1", "org-1", provider="gmail")

    with pytest.raises(ValueError, match="purpose"):
        verify_oauth_state(state, provider="microsoft")

    state = sign_oauth_state("user-1", "org-1", provider="microsoft")

    with pytest.raises(ValueError, match="purpose"):
        verify_oauth_state(state, provider="gmail")

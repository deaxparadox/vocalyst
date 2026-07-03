"""Unit tests for :mod:`common.security.jwt`.

Pure-Python — no DB, no Redis, no HTTP.
"""

from __future__ import annotations

import time
import uuid

import pytest

from common.security.jwt import create_refresh_token, create_token, decode_token


pytestmark = pytest.mark.unit


def test_create_and_decode_access_token_round_trip():
    sub = str(uuid.uuid4())
    org_id = str(uuid.uuid4())
    token = create_token(sub, org_id)
    payload = decode_token(token)
    assert payload is not None
    assert payload["sub"] == sub
    assert payload["organization_id"] == org_id
    assert "exp" in payload


def test_decode_invalid_token_returns_none():
    assert decode_token("not.a.jwt") is None
    assert decode_token("") is None


def test_refresh_token_carries_type_claim():
    sub = str(uuid.uuid4())
    token = create_refresh_token(sub)
    payload = decode_token(token)
    assert payload is not None
    assert payload["sub"] == sub
    assert payload.get("type") == "refresh"


def test_access_and_refresh_tokens_are_distinct():
    sub = str(uuid.uuid4())
    a = create_token(sub, str(uuid.uuid4()))
    r = create_refresh_token(sub)
    assert a != r


def test_tampered_token_fails_to_decode():
    token = create_token("user-1", "org-1")
    # Flip a character in the MIDDLE of the signature segment rather than
    # the last one: base64url has no padding, so when the encoded byte
    # count isn't a multiple of 3, the final character's low bits are
    # unused filler -- flipping certain values there can decode to the
    # identical byte and make this test flaky depending on payload length
    # (confirmed: this happened once every few runs with a random-length
    # organization_id claim). A middle character has no such filler bits.
    head, payload, sig = token.split(".")
    mid = len(sig) // 2
    flipped_char = "A" if sig[mid] != "A" else "B"
    bad_sig = sig[:mid] + flipped_char + sig[mid + 1 :]
    bad = ".".join([head, payload, bad_sig])
    assert decode_token(bad) is None


def test_token_expiry_is_in_the_future():
    payload = decode_token(create_token("user-x", str(uuid.uuid4())))
    assert payload is not None
    assert payload["exp"] > int(time.time())

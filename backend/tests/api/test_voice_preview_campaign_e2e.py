"""End-to-end check that /tts/voice-preview resolves the SAME effective
voice a live call would use, via the shared
``TelephonyService.resolve_effective_voice`` resolver.

Regression coverage for the bug where a campaign's voice override was
correctly persisted and previewed by-value, but never reached the live
booking-worker TTS call (dispatch_meta never carried it, and the worker
only ever read the playbook's own Redis-cached voice_id).
"""

from __future__ import annotations

import uuid

import pytest

from main import app
from modules.tts.dependencies import get_tts

pytestmark = pytest.mark.api


def _seed_playbook(client, headers) -> str:
    r = client.get("/api/v1/playbooks", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["playbooks"][0]["id"]


def _create_draft_campaign(client, headers, playbook_id: str) -> str:
    r = client.post(
        "/api/v1/campaigns",
        json={
            "name": f"Voice Preview {uuid.uuid4().hex[:6]}",
            "playbook_id": playbook_id,
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


class _FakeTTS:
    """Records the voice_id it was asked to synthesize, no real API call."""

    default_voice_id = "env-fallback-voice"

    def __init__(self):
        self.calls: list[dict] = []

    async def synthesize(self, text, voice_id=None, model_id=None, output_format=None):
        self.calls.append({"voice_id": voice_id})
        return b"FAKE_AUDIO_BYTES"


@pytest.fixture
def fake_tts():
    fake = _FakeTTS()
    app.dependency_overrides[get_tts] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_tts, None)


def test_preview_resolves_campaign_voice_override(client, unique_user, auth_headers, fake_tts):
    playbook_id = _seed_playbook(client, auth_headers)
    campaign_id = _create_draft_campaign(client, auth_headers, playbook_id)

    r = client.patch(
        f"/api/v1/campaigns/{campaign_id}",
        json={
            "voice_provider": "elevenlabs",
            "voice_id": "OVERRIDE_VOICE_ID",
            "voice_name": "Test Override Voice",
        },
        headers=auth_headers,
    )
    assert r.status_code == 200, r.text

    r = client.post(
        "/api/v1/tts/voice-preview",
        json={"campaign_id": campaign_id, "text": "hello"},
        headers=auth_headers,
    )
    assert r.status_code == 200, r.text
    assert fake_tts.calls[-1]["voice_id"] == "OVERRIDE_VOICE_ID"


def test_preview_falls_back_to_playbook_default_when_no_override(
    client, unique_user, auth_headers, fake_tts
):
    playbook_id = _seed_playbook(client, auth_headers)
    campaign_id = _create_draft_campaign(client, auth_headers, playbook_id)

    playbook_voice_id = client.get(
        f"/api/v1/playbooks/{playbook_id}", headers=auth_headers
    ).json().get("voice_id")

    r = client.post(
        "/api/v1/tts/voice-preview",
        json={"campaign_id": campaign_id, "text": "hello"},
        headers=auth_headers,
    )
    assert r.status_code == 200, r.text
    # No campaign override was set, so it falls through to whatever the
    # playbook's own voice_id is (may itself be None for a fresh playbook).
    assert fake_tts.calls[-1]["voice_id"] == playbook_voice_id


def test_preview_falls_back_to_default_voice_id_when_campaign_missing(
    client, unique_user, auth_headers, fake_tts
):
    r = client.post(
        "/api/v1/tts/voice-preview",
        json={"campaign_id": str(uuid.uuid4()), "text": "hello"},
        headers=auth_headers,
    )
    assert r.status_code == 200, r.text
    assert fake_tts.calls[-1]["voice_id"] is None

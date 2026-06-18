"""HTTP coverage for /api/v1/playbooks (CRUD, publish, archive, test)."""

from __future__ import annotations

import uuid

import pytest


pytestmark = pytest.mark.api


def _payload(name: str | None = None) -> dict:
    return {
        "name": name or f"PB {uuid.uuid4().hex[:6]}",
        "framework": "BANT",
        "persona_name": "outbound_sdr",
        "opening_line": "Hi, this is Aifficient.",
        "fields": [
            {
                "key": "budget",
                "display_name": "Budget",
                "weight": 2,
                "required": True,
                "cue_patterns": [r"\$\d+", "budget"],
            }
        ],
        "branches": [
            {
                "id": "warm",
                "name": "Warm lead",
                "priority": 50,
                "when": {"min_score": 50},
                "then": {"objective": "book a demo"},
            }
        ],
    }


def test_list_playbooks_seeds_defaults_for_new_org(client, auth_headers):
    r = client.get("/api/v1/playbooks", headers=auth_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    names = {p["name"] for p in body["playbooks"]}
    # Defaults at minimum contain a BANT template.
    assert any("BANT" in n or "bant" in n.lower() for n in names)


def test_create_get_update_publish_archive_cycle(client, auth_headers):
    create = client.post(
        "/api/v1/playbooks", json=_payload(), headers=auth_headers
    )
    assert create.status_code == 201, create.text
    pb_id = create.json()["id"]

    fetched = client.get(f"/api/v1/playbooks/{pb_id}", headers=auth_headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == pb_id

    updated = client.patch(
        f"/api/v1/playbooks/{pb_id}",
        json={"description": "tweaked"},
        headers=auth_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "tweaked"

    published = client.post(
        f"/api/v1/playbooks/{pb_id}/publish", json={}, headers=auth_headers
    )
    assert published.status_code == 200
    assert published.json()["status"] == "active"

    archived = client.post(
        f"/api/v1/playbooks/{pb_id}/archive", json={}, headers=auth_headers
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"


def test_publish_creates_a_version(client, auth_headers):
    r = client.post("/api/v1/playbooks", json=_payload(), headers=auth_headers)
    pb_id = r.json()["id"]
    client.post(f"/api/v1/playbooks/{pb_id}/publish", json={}, headers=auth_headers)
    versions = client.get(
        f"/api/v1/playbooks/{pb_id}/versions", headers=auth_headers
    )
    assert versions.status_code == 200
    body = versions.json()
    assert body["versions"], body
    assert body["versions"][0]["version"] >= 1


def test_test_endpoint_returns_branches_for_strong_input(client, auth_headers):
    r = client.post("/api/v1/playbooks", json=_payload(), headers=auth_headers)
    pb_id = r.json()["id"]
    client.post(f"/api/v1/playbooks/{pb_id}/publish", json={}, headers=auth_headers)

    test = client.post(
        f"/api/v1/playbooks/{pb_id}/test",
        json={"user_text": "budget is $50,000 this quarter"},
        headers=auth_headers,
    )
    assert test.status_code == 200, test.text
    body = test.json()
    assert "rendered_system_prompt" in body
    assert "branches_fired" in body


def test_preview_endpoint_returns_system_prompt(client, auth_headers):
    r = client.post("/api/v1/playbooks", json=_payload(), headers=auth_headers)
    pb_id = r.json()["id"]
    preview = client.get(
        f"/api/v1/playbooks/{pb_id}/preview", headers=auth_headers
    )
    assert preview.status_code == 200
    body = preview.json()
    assert "rendered_system_prompt" in body
    assert len(body["rendered_system_prompt"]) > 50


def test_objections_save_and_test_match_send_information(client, auth_headers):
  """Objection rules persist and the test endpoint matches prospect phrasing."""
  objections = [
      {
          "objection_type": "send_information",
          "objection_trigger": "send me information",
          "objection_response": (
              "Absolutely, I can do that. But honestly, it might make more "
              "sense to spend 10 minutes together first so I can show you "
              "how it works. Would tomorrow or Thursday be easier?"
          ),
          "fallback_response": (
              "Would it be unreasonable to spend 10 minutes seeing how it works?"
          ),
      }
  ]
  payload = _payload()
  payload["objections"] = objections

  create = client.post(
      "/api/v1/playbooks", json=payload, headers=auth_headers
  )
  assert create.status_code == 201, create.text
  pb_id = create.json()["id"]

  fetched = client.get(f"/api/v1/playbooks/{pb_id}", headers=auth_headers)
  assert fetched.status_code == 200
  saved = fetched.json().get("objections") or []
  assert len(saved) == 1
  assert saved[0]["objection_type"] == "send_information"

  test = client.post(
      f"/api/v1/playbooks/{pb_id}/test",
      json={"user_text": "Can you just send me some information?"},
      headers=auth_headers,
  )
  assert test.status_code == 200, test.text
  body = test.json()
  assert body.get("objection_matched") is not None
  assert body["objection_matched"]["objection_type"] == "send_information"
  assert "10 minutes" in body["objection_matched"]["objection_response"]
  assert "Objection handling" in body["rendered_system_prompt"]
  assert "send_information" in body["rendered_system_prompt"].lower() or (
      "Send Information" in body["rendered_system_prompt"]
  )


def test_duplicate_endpoint_creates_new_draft(client, auth_headers):
    r = client.post("/api/v1/playbooks", json=_payload(), headers=auth_headers)
    pb_id = r.json()["id"]
    dup = client.post(
        f"/api/v1/playbooks/{pb_id}/duplicate", json={}, headers=auth_headers
    )
    assert dup.status_code == 200
    body = dup.json()
    assert body["id"] != pb_id
    assert body["status"] == "draft"


# ---------------------------------------------------------------------------
# Regression tests — null clearing via PATCH (Fix: model_fields_set semantics)
# ---------------------------------------------------------------------------


def _create_with_values(client, auth_headers) -> str:
    """Helper: create a playbook with non-null values on every clearable field."""
    payload = _payload()
    payload.update(
        {
            "description": "original description",
            "system_prompt": "original prompt",
            "opening_line": "Hello from original",
            "default_objective": "book a meeting",
            "company_name": "Acme Corp",
            "company_intro": "We build great things",
            "company_description": "A leading tech company",
            "value_proposition": "Save 10 hours a week",
            "agent_name": "Alex",
            "voice_id": "test-voice-id",
            "voice_name": "Test Voice",
            "voice_gender": "female",
            "voice_accent": "US",
            "voice_language": "en",
            "voice_provider": "elevenlabs",
        }
    )
    r = client.post("/api/v1/playbooks", json=payload, headers=auth_headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_patch_clears_description_when_null_sent(client, auth_headers):
    """Sending description: null must clear the field; GET after confirms it."""
    pb_id = _create_with_values(client, auth_headers)
    fetched = client.get(f"/api/v1/playbooks/{pb_id}", headers=auth_headers)
    assert fetched.json()["description"] == "original description"

    r = client.patch(
        f"/api/v1/playbooks/{pb_id}",
        json={"description": None},
        headers=auth_headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["description"] is None

    refetched = client.get(f"/api/v1/playbooks/{pb_id}", headers=auth_headers)
    assert refetched.json()["description"] is None


def test_patch_clears_company_name_when_null_sent(client, auth_headers):
    """Sending company_name: null must clear the field; GET after confirms it."""
    pb_id = _create_with_values(client, auth_headers)

    r = client.patch(
        f"/api/v1/playbooks/{pb_id}",
        json={"company_name": None},
        headers=auth_headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["company_name"] is None

    refetched = client.get(f"/api/v1/playbooks/{pb_id}", headers=auth_headers)
    assert refetched.json()["company_name"] is None


def test_patch_clears_system_prompt_when_null_sent(client, auth_headers):
    """Sending system_prompt: null must clear the field."""
    pb_id = _create_with_values(client, auth_headers)

    r = client.patch(
        f"/api/v1/playbooks/{pb_id}",
        json={"system_prompt": None},
        headers=auth_headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["system_prompt"] is None

    refetched = client.get(f"/api/v1/playbooks/{pb_id}", headers=auth_headers)
    assert refetched.json()["system_prompt"] is None


def test_patch_clears_voice_fields_when_null_sent(client, auth_headers):
    """Sending voice_id / voice_name as null must clear those fields."""
    pb_id = _create_with_values(client, auth_headers)
    fetched = client.get(f"/api/v1/playbooks/{pb_id}", headers=auth_headers)
    assert fetched.json()["voice_id"] == "test-voice-id"

    r = client.patch(
        f"/api/v1/playbooks/{pb_id}",
        json={"voice_id": None, "voice_name": None, "voice_gender": None,
              "voice_accent": None, "voice_language": None},
        headers=auth_headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["voice_id"] is None
    assert body["voice_name"] is None
    assert body["voice_gender"] is None
    assert body["voice_accent"] is None
    assert body["voice_language"] is None

    refetched = client.get(f"/api/v1/playbooks/{pb_id}", headers=auth_headers)
    refbody = refetched.json()
    assert refbody["voice_id"] is None
    assert refbody["voice_name"] is None


def test_patch_omitted_field_preserves_existing_value(client, auth_headers):
    """A PATCH that omits a field entirely must leave the existing DB value unchanged."""
    pb_id = _create_with_values(client, auth_headers)

    # PATCH only the name — every other field must remain as originally set.
    r = client.patch(
        f"/api/v1/playbooks/{pb_id}",
        json={"name": "Updated Name Only"},
        headers=auth_headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "Updated Name Only"
    assert body["description"] == "original description"
    assert body["company_name"] == "Acme Corp"
    assert body["system_prompt"] == "original prompt"
    assert body["voice_id"] == "test-voice-id"


def test_patch_multiple_nullable_fields_in_one_request(client, auth_headers):
    """Clearing several fields at once in a single PATCH must persist all of them."""
    pb_id = _create_with_values(client, auth_headers)

    r = client.patch(
        f"/api/v1/playbooks/{pb_id}",
        json={
            "description": None,
            "company_intro": None,
            "company_description": None,
            "value_proposition": None,
            "opening_line": None,
        },
        headers=auth_headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["description"] is None
    assert body["company_intro"] is None
    assert body["company_description"] is None
    assert body["value_proposition"] is None
    assert body["opening_line"] is None

    # Confirm persistence via a fresh GET.
    refetched = client.get(f"/api/v1/playbooks/{pb_id}", headers=auth_headers)
    rb = refetched.json()
    assert rb["description"] is None
    assert rb["company_intro"] is None
    assert rb["opening_line"] is None
    # Fields not included in the PATCH must still have original values.
    assert rb["company_name"] == "Acme Corp"
    assert rb["system_prompt"] == "original prompt"

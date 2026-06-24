"""Unit tests for the playbook generator's deterministic core.

Covers the no-network path: JSON parsing, CLI-field injection, schema
validation, and labeled output formatting. Fetch + LLM calls are not
exercised here (they need Firecrawl/OpenAI).
"""

from __future__ import annotations

import json

import pytest

from scripts.generate_playbook import (
    GeneratorError,
    format_output,
    parse_playbook,
)


def _valid_llm_json() -> str:
    return json.dumps(
        {
            "name": "Kia Ora Digital – Discovery Outreach",
            "agent_name": "ModelProposed",
            "opening_line": "Hi, this is Sarah from Kia Ora Digital.",
            "default_objective": "Book a 15-minute discovery call.",
            "company_name": "Kia Ora Digital",
            "company_intro": "Kia Ora Digital is a ChatGPT-marketing specialist.",
            "company_description": "They help UK SMBs adopt AI marketing.",
            "value_proposition": "Done-for-you AI marketing that saves time.",
            "fields": [
                {
                    "key": "budget",
                    "display_name": "Budget",
                    "description": "Do they have budget allocated?",
                    "weight": 4,
                    "required": True,
                },
                {
                    "key": "authority",
                    "display_name": "Authority",
                    "description": "Are they the decision maker?",
                    "weight": 3,
                    "required": False,
                },
            ],
            "objections": [
                {
                    "objection_type": "no_budget",
                    "objection_trigger": "We can't afford it",
                    "objection_response": "Many clients start small.",
                    "fallback_response": "Can I send pricing options?",
                },
                {
                    "objection_type": "not_interested",
                    "objection_trigger": "Not interested",
                    "objection_response": "Totally understand — may I ask why?",
                    "fallback_response": "I'll keep it brief.",
                },
            ],
        }
    )


def test_parse_playbook_injects_cli_fields():
    pb = parse_playbook(
        _valid_llm_json(), framework="MEDDICC", persona="account_exec", agent_name="Alex"
    )
    # CLI controls framework + persona; agent_name overrides the model's value.
    assert pb.framework == "MEDDICC"
    assert pb.persona_name == "account_exec"
    assert pb.agent_name == "Alex"
    assert len(pb.fields) == 2
    assert pb.objections[0].objection_type == "no_budget"


def test_parse_playbook_keeps_model_agent_name_when_not_overridden():
    pb = parse_playbook(
        _valid_llm_json(), framework="BANT", persona="outbound_sdr", agent_name=None
    )
    assert pb.agent_name == "ModelProposed"
    assert pb.framework == "BANT"


def test_parse_playbook_strips_code_fences():
    fenced = "```json\n" + _valid_llm_json() + "\n```"
    pb = parse_playbook(fenced, framework="BANT", persona="outbound_sdr", agent_name=None)
    assert pb.company_name == "Kia Ora Digital"


def test_parse_playbook_rejects_non_json():
    with pytest.raises(GeneratorError, match="did not return valid JSON"):
        parse_playbook("not json at all", framework="BANT", persona="x", agent_name=None)


def test_parse_playbook_rejects_bad_objection_type():
    bad = json.loads(_valid_llm_json())
    bad["objections"][0]["objection_type"] = "totally_made_up"
    with pytest.raises(GeneratorError, match="failed validation"):
        parse_playbook(
            json.dumps(bad), framework="BANT", persona="outbound_sdr", agent_name=None
        )


def test_format_output_has_all_labeled_sections():
    pb = parse_playbook(
        _valid_llm_json(), framework="BANT", persona="outbound_sdr", agent_name="Sarah"
    )
    out = format_output(pb, url="https://www.kiaoradigital.co.uk/")
    for label in (
        "=== NAME ===",
        "=== FRAMEWORK ===",
        "=== PERSONA ===",
        "=== AGENT NAME ===",
        "=== COMPANY NAME ===",
        "=== VALUE PROPOSITION ===",
        "=== OPENING LINE ===",
        "=== QUALIFICATION FIELDS ===",
        "=== OBJECTIONS ===",
        "=== NOTE ===",
    ):
        assert label in out
    # qualification + objection rendering
    assert "Budget (key: budget, weight: 4, required: yes)" in out
    assert "type: no_budget" in out
    assert "Kia Ora Digital" in out

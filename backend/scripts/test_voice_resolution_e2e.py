#!/usr/bin/env python3
"""End-to-end resolution tests for VoiceResolver — Phase 4B final validation.

Validates:
  0. JSON structure and field values
  1. Map loaded correctly from VOICE_COUNTRY_MAP_JSON
  2. US  (+14155551234)  — P1 direct hit, both genders
  3. GB  (+442071234567) — P1 direct hit, both genders
  4. AU  (+61412345678)  — P1 male, P2 fallback female → US
  5. CA  (+16135551234)  — P2 fallback both genders → US
  6. IN  (+919876543210) — P2 fallback both genders → US
  7. Unknown country (UZ +998901234567) — SOURCE_UNRESOLVED
  8. Empty map → SOURCE_UNRESOLVED (map_not_configured)

Run from repo root or backend/:
    python backend/scripts/test_voice_resolution_e2e.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

REPO_BACKEND = Path(__file__).resolve().parents[1]
if str(REPO_BACKEND) not in sys.path:
    sys.path.insert(0, str(REPO_BACKEND))

# ── Set env BEFORE any project imports ───────────────────────────────────────
# Pydantic BaseSettings reads env vars at instantiation; these must be present
# before config.settings is first imported.

PROD_MAP_JSON = (
    '{"US":{"female":"EXAVITQu4vr4xnSDxMaL","male":"nPczCjzI2devNBz1zQrb","accent":"US"},'
    '"GB":{"female":"Xb7hH8MSUJpSbSDYk0k2","male":"JBFqnCBsd6RMkjVDRZzb","accent":"UK"},'
    '"AU":{"female":null,"male":"IKne3meq5aSn9XLyUdCD","accent":"AU","fallback":"US"},'
    '"CA":{"female":null,"male":null,"accent":"CA","fallback":"US"},'
    '"IN":{"female":null,"male":null,"accent":"IN","fallback":"US"}}'
)

os.environ["VOICE_COUNTRY_MAP_JSON"]                  = PROD_MAP_JSON
os.environ["COUNTRY_BASED_VOICE_ENABLED"]             = "true"
os.environ["COUNTRY_BASED_VOICE_DEFAULT_GENDER"]      = "female"
os.environ["COUNTRY_VOICE_REGISTRY_FALLBACK_ENABLED"] = "false"

# ── Project imports ───────────────────────────────────────────────────────────
from modules.tts.voice_resolver import (  # noqa: E402
    SOURCE_COUNTRY_MAP,
    SOURCE_COUNTRY_MAP_FALLBACK,
    SOURCE_UNRESOLVED,
    VoiceResolver,
)
from config.voice_country_map import get_voice_country_map  # noqa: E402

# ── Test harness ──────────────────────────────────────────────────────────────
SEP = "-" * 66
_PASS = 0
_FAIL = 0


def _section(title: str) -> None:
    print(f"\n{SEP}\n  {title}\n{SEP}")


def _ok(name: str) -> None:
    global _PASS
    _PASS += 1
    print(f"  PASS  {name}")


def _fail(name: str, detail: str) -> None:
    global _FAIL
    _FAIL += 1
    print(f"  FAIL  {name}: {detail}")


def chk(name: str, got, expected) -> None:
    if got == expected:
        _ok(name)
    else:
        _fail(name, f"expected {expected!r}, got {got!r}")


def resolve(to_number: str, gender: str = "female"):
    return VoiceResolver().resolve(to_number=to_number, gender=gender)


# ─────────────────────────────────────────────────────────────────────────────
# TEST 0 — JSON Validation
# ─────────────────────────────────────────────────────────────────────────────
_section("TEST 0 — JSON Validation")

try:
    parsed = json.loads(PROD_MAP_JSON)
    _ok("json_parses_without_error")
    chk("is_object",            isinstance(parsed, dict), True)
    chk("has_US_key",           "US" in parsed,  True)
    chk("has_GB_key",           "GB" in parsed,  True)
    chk("has_AU_key",           "AU" in parsed,  True)
    chk("has_CA_key",           "CA" in parsed,  True)
    chk("has_IN_key",           "IN" in parsed,  True)
    chk("no_UK_key",            "UK" not in parsed, True)   # must be GB not UK
    chk("US_female",            parsed["US"]["female"],    "EXAVITQu4vr4xnSDxMaL")
    chk("US_male",              parsed["US"]["male"],      "nPczCjzI2devNBz1zQrb")
    chk("US_accent",            parsed["US"]["accent"],    "US")
    chk("GB_female",            parsed["GB"]["female"],    "Xb7hH8MSUJpSbSDYk0k2")
    chk("GB_male",              parsed["GB"]["male"],      "JBFqnCBsd6RMkjVDRZzb")
    chk("GB_accent",            parsed["GB"]["accent"],    "UK")
    chk("AU_male",              parsed["AU"]["male"],      "IKne3meq5aSn9XLyUdCD")
    chk("AU_female_null",       parsed["AU"]["female"],    None)
    chk("AU_accent",            parsed["AU"]["accent"],    "AU")
    chk("AU_fallback",          parsed["AU"]["fallback"],  "US")
    chk("CA_female_null",       parsed["CA"]["female"],    None)
    chk("CA_male_null",         parsed["CA"]["male"],      None)
    chk("CA_fallback",          parsed["CA"]["fallback"],  "US")
    chk("IN_female_null",       parsed["IN"]["female"],    None)
    chk("IN_male_null",         parsed["IN"]["male"],      None)
    chk("IN_fallback",          parsed["IN"]["fallback"],  "US")
except json.JSONDecodeError as exc:
    _fail("json_parses_without_error", str(exc))

# ─────────────────────────────────────────────────────────────────────────────
# TEST 1 — Map loaded from env
# ─────────────────────────────────────────────────────────────────────────────
_section("TEST 1 — Map loaded from VOICE_COUNTRY_MAP_JSON")

the_map = get_voice_country_map()
chk("map_not_empty",        bool(the_map), True)
chk("map_entry_count",      len(the_map),  5)

us = the_map.get("US")
chk("US_entry_exists",      us is not None, True)
if us:
    chk("US_entry_female",  us.female,  "EXAVITQu4vr4xnSDxMaL")
    chk("US_entry_male",    us.male,    "nPczCjzI2devNBz1zQrb")
    chk("US_entry_accent",  us.accent,  "US")

gb = the_map.get("GB")
chk("GB_entry_exists",      gb is not None, True)
if gb:
    chk("GB_entry_female",  gb.female,  "Xb7hH8MSUJpSbSDYk0k2")
    chk("GB_entry_male",    gb.male,    "JBFqnCBsd6RMkjVDRZzb")
    chk("GB_entry_accent",  gb.accent,  "UK")

au = the_map.get("AU")
chk("AU_entry_exists",      au is not None, True)
if au:
    chk("AU_entry_male",    au.male,    "IKne3meq5aSn9XLyUdCD")
    chk("AU_entry_female",  au.female,  None)
    chk("AU_entry_fallback", au.fallback, "US")
    chk("AU_entry_accent",  au.accent,  "AU")

ca = the_map.get("CA")
chk("CA_entry_exists",      ca is not None, True)
if ca:
    chk("CA_fallback",      ca.fallback, "US")

chk("no_UK_in_map",         "UK" not in the_map, True)

# ─────────────────────────────────────────────────────────────────────────────
# TEST 2 — US
# ─────────────────────────────────────────────────────────────────────────────
_section("TEST 2 — US (+14155551234) — P1 direct hit")

r = resolve("+14155551234", "female")
chk("US_f_source",          r.source,           SOURCE_COUNTRY_MAP)
chk("US_f_voice_id",        r.voice_id,         "EXAVITQu4vr4xnSDxMaL")
chk("US_f_voice_name",      r.voice_name,       "Sarah")
chk("US_f_accent",          r.accent,           "US")
chk("US_f_country",         r.country_detected, "US")
chk("US_f_provider",        r.provider,         "elevenlabs")

r = resolve("+14155551234", "male")
chk("US_m_source",          r.source,           SOURCE_COUNTRY_MAP)
chk("US_m_voice_id",        r.voice_id,         "nPczCjzI2devNBz1zQrb")
chk("US_m_voice_name",      r.voice_name,       "Brian")

# ─────────────────────────────────────────────────────────────────────────────
# TEST 3 — GB
# ─────────────────────────────────────────────────────────────────────────────
_section("TEST 3 — GB (+442071234567) — P1 direct hit")

r = resolve("+442071234567", "female")
chk("GB_f_source",          r.source,           SOURCE_COUNTRY_MAP)
chk("GB_f_voice_id",        r.voice_id,         "Xb7hH8MSUJpSbSDYk0k2")
chk("GB_f_voice_name",      r.voice_name,       "Sophie")
chk("GB_f_accent",          r.accent,           "UK")
chk("GB_f_country",         r.country_detected, "GB")

r = resolve("+442071234567", "male")
chk("GB_m_source",          r.source,           SOURCE_COUNTRY_MAP)
chk("GB_m_voice_id",        r.voice_id,         "JBFqnCBsd6RMkjVDRZzb")
chk("GB_m_voice_name",      r.voice_name,       "George")

# ─────────────────────────────────────────────────────────────────────────────
# TEST 4 — AU  (male = P1 native; female = P2 fallback → US)
# ─────────────────────────────────────────────────────────────────────────────
_section("TEST 4 — AU (+61412345678) — male P1, female P2 fallback to US")

r = resolve("+61412345678", "male")
chk("AU_m_source",          r.source,           SOURCE_COUNTRY_MAP)
chk("AU_m_voice_id",        r.voice_id,         "IKne3meq5aSn9XLyUdCD")
chk("AU_m_voice_name",      r.voice_name,       "Charlie")
chk("AU_m_accent",          r.accent,           "AU")
chk("AU_m_country",         r.country_detected, "AU")

r = resolve("+61412345678", "female")
chk("AU_f_source",          r.source,           SOURCE_COUNTRY_MAP_FALLBACK)
chk("AU_f_voice_id",        r.voice_id,         "EXAVITQu4vr4xnSDxMaL")
chk("AU_f_voice_name",      r.voice_name,       "Sarah")
chk("AU_f_country",         r.country_detected, "AU")  # country stays AU even on fallback

# ─────────────────────────────────────────────────────────────────────────────
# TEST 5 — CA  (no native voices → P2 fallback → US)
# ─────────────────────────────────────────────────────────────────────────────
_section("TEST 5 — CA (+16135551234) — P2 fallback to US, both genders")

r = resolve("+16135551234", "female")
chk("CA_f_source",          r.source,           SOURCE_COUNTRY_MAP_FALLBACK)
chk("CA_f_voice_id",        r.voice_id,         "EXAVITQu4vr4xnSDxMaL")
chk("CA_f_voice_name",      r.voice_name,       "Sarah")
chk("CA_f_country",         r.country_detected, "CA")

r = resolve("+16135551234", "male")
chk("CA_m_source",          r.source,           SOURCE_COUNTRY_MAP_FALLBACK)
chk("CA_m_voice_id",        r.voice_id,         "nPczCjzI2devNBz1zQrb")
chk("CA_m_voice_name",      r.voice_name,       "Brian")
chk("CA_m_country",         r.country_detected, "CA")

# ─────────────────────────────────────────────────────────────────────────────
# TEST 6 — IN  (no native voices → P2 fallback → US)
# ─────────────────────────────────────────────────────────────────────────────
_section("TEST 6 — IN (+919876543210) — P2 fallback to US, both genders")

r = resolve("+919876543210", "female")
chk("IN_f_source",          r.source,           SOURCE_COUNTRY_MAP_FALLBACK)
chk("IN_f_voice_id",        r.voice_id,         "EXAVITQu4vr4xnSDxMaL")
chk("IN_f_country",         r.country_detected, "IN")

r = resolve("+919876543210", "male")
chk("IN_m_source",          r.source,           SOURCE_COUNTRY_MAP_FALLBACK)
chk("IN_m_voice_id",        r.voice_id,         "nPczCjzI2devNBz1zQrb")
chk("IN_m_voice_name",      r.voice_name,       "Brian")
chk("IN_m_country",         r.country_detected, "IN")

# ─────────────────────────────────────────────────────────────────────────────
# TEST 7 — Unknown country  (UZ +998901234567 → not in map → SOURCE_UNRESOLVED)
# ─────────────────────────────────────────────────────────────────────────────
_section("TEST 7 — Unknown country (+998901234567 = UZ) — SOURCE_UNRESOLVED")

r = resolve("+998901234567", "female")
chk("UZ_source",            r.source,           SOURCE_UNRESOLVED)
chk("UZ_voice_id_none",     r.voice_id,         None)
chk("UZ_country_detected",  r.country_detected, "UZ")

# ─────────────────────────────────────────────────────────────────────────────
# TEST 8 — Empty map  → map_not_configured → SOURCE_UNRESOLVED
# ─────────────────────────────────────────────────────────────────────────────
_section("TEST 8 — Empty map -> SOURCE_UNRESOLVED (map_not_configured)")

with patch("modules.tts.voice_resolver.get_voice_country_map", return_value={}):
    r = VoiceResolver().resolve(to_number="+14155551234", gender="female")

chk("empty_map_source",     r.source,   SOURCE_UNRESOLVED)
chk("empty_map_voice_id",   r.voice_id, None)

# ─────────────────────────────────────────────────────────────────────────────
# Summary
# ─────────────────────────────────────────────────────────────────────────────
total = _PASS + _FAIL
print(f"\n{SEP}")
if _FAIL == 0:
    print(f"  E2E RESULT: {_PASS}/{total} passed  OK")
else:
    print(f"  E2E RESULT: {_PASS}/{total} passed  ({_FAIL} FAILED)")
print(SEP)
sys.exit(1 if _FAIL else 0)

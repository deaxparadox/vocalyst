#!/usr/bin/env python3
"""Phase 5 — Comprehensive unit tests for the country-based voice resolver.

Covers:
  1.  detect_country()         — valid numbers, invalid, edge cases, never raises
  2.  VoiceResolution          — default values, frozen dataclass
  3.  P1 direct hit            — country + entry + voice_id found
  4.  P2 fallback country      — null native voice, fallback works / fallback null / fallback missing
  5.  P4 unresolved paths      — empty map, country unknown, not in map, null voice no fallback
  6.  Gender normalisation     — None / invalid / uppercase all default to correct voice
  7.  Provider gating          — non-EL provider → SOURCE_UNRESOLVED immediately
  8.  Exception safety         — resolver never raises, returns SOURCE_UNRESOLVED on any error
  9.  Backward compatibility   — empty map = P4, existing playbook voice_id skips resolver
  10. Production smoke test    — real phone numbers against the full production map

Run from repo root or backend/:
    python backend/scripts/test_phase5_comprehensive.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import patch

REPO_BACKEND = Path(__file__).resolve().parents[1]
if str(REPO_BACKEND) not in sys.path:
    sys.path.insert(0, str(REPO_BACKEND))

# ── Set env BEFORE any project imports ───────────────────────────────────────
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
from modules.telephony.phone_utils import detect_country  # noqa: E402
from modules.tts.voice_resolver import (  # noqa: E402
    SOURCE_COUNTRY_MAP,
    SOURCE_COUNTRY_MAP_FALLBACK,
    SOURCE_REGISTRY_GENDER,
    SOURCE_UNRESOLVED,
    VoiceResolution,
    VoiceResolver,
)
from config.voice_country_map import CountryVoiceEntry  # noqa: E402

# ── Test harness ──────────────────────────────────────────────────────────────
SEP = "-" * 66
_PASS = 0
_FAIL = 0
_SECTION = [""]


def _section(title: str) -> None:
    _SECTION[0] = title
    print(f"\n{SEP}\n  {title}\n{SEP}")


def _ok(name: str) -> None:
    global _PASS
    _PASS += 1
    print(f"  PASS  {name}")


def _fail(name: str, detail: str) -> None:
    global _FAIL
    _FAIL += 1
    print(f"  FAIL  [{_SECTION[0]}] {name}: {detail}")


def chk(name: str, got, expected) -> None:
    if got == expected:
        _ok(name)
    else:
        _fail(name, f"expected {expected!r}, got {got!r}")


def chk_true(name: str, cond: bool) -> None:
    if cond:
        _ok(name)
    else:
        _fail(name, "condition was False")


def chk_none(name: str, got) -> None:
    chk(name, got, None)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _entry(female=None, male=None, accent="US", fallback=None) -> CountryVoiceEntry:
    return CountryVoiceEntry(male=male, female=female, accent=accent, fallback=fallback)


BOTH = _entry(female="F_ID", male="M_ID", accent="US")
US_FULL = _entry(female="EXAVITQu4vr4xnSDxMaL", male="nPczCjzI2devNBz1zQrb", accent="US")

_R = "modules.tts.voice_resolver"   # shorthand for patch targets


def _resolve(number: str, gender: str = "female", provider: str | None = None):
    return VoiceResolver().resolve(to_number=number, gender=gender, provider=provider)


# ═════════════════════════════════════════════════════════════════════════════
# 1. detect_country()
# ═════════════════════════════════════════════════════════════════════════════
_section("1. detect_country()")

chk("US",                 detect_country("+14155551234"),   "US")
chk("GB",                 detect_country("+442071234567"),   "GB")
chk("AU",                 detect_country("+61412345678"),    "AU")
chk("CA",                 detect_country("+16135551234"),    "CA")
chk("IN",                 detect_country("+919876543210"),   "IN")
chk("UZ_not_mapped",      detect_country("+998901234567"),   "UZ")
chk_none("empty_string",  detect_country(""))
chk_none("too_short",     detect_country("+1"))
chk_none("garbage",       detect_country("not-a-number"))

# Must never raise regardless of input type
for bad in [None, 123, [], {}]:  # type: ignore[list-item]
    try:
        result = detect_country(bad)  # type: ignore[arg-type]
        _ok(f"no_raise_on_{type(bad).__name__}")
    except Exception as exc:
        _fail(f"no_raise_on_{type(bad).__name__}", str(exc))

# ═════════════════════════════════════════════════════════════════════════════
# 2. VoiceResolution defaults and frozen guarantee
# ═════════════════════════════════════════════════════════════════════════════
_section("2. VoiceResolution defaults and frozen guarantee")

d = VoiceResolution()
chk_none("default_voice_id",         d.voice_id)
chk_none("default_voice_name",       d.voice_name)
chk("default_provider",              d.provider,        "elevenlabs")
chk_none("default_accent",           d.accent)
chk_none("default_country",          d.country_detected)
chk("default_source",                d.source,          SOURCE_UNRESOLVED)

try:
    d.voice_id = "x"  # type: ignore[misc]
    _fail("frozen_raises_on_set", "should have raised FrozenInstanceError")
except Exception:
    _ok("frozen_raises_on_set")

# ═════════════════════════════════════════════════════════════════════════════
# 3. P1 — direct country map hit
# ═════════════════════════════════════════════════════════════════════════════
_section("3. P1 — direct country map hit")

with patch(f"{_R}.detect_country", return_value="US"), \
     patch(f"{_R}.get_entry", return_value=BOTH), \
     patch(f"{_R}.get_voice_country_map", return_value={"US": BOTH}):
    r = _resolve("+14155551234", "female")
chk("P1_f_source",    r.source,           SOURCE_COUNTRY_MAP)
chk("P1_f_voice_id",  r.voice_id,         "F_ID")
chk("P1_f_country",   r.country_detected, "US")
chk("P1_f_accent",    r.accent,           "US")

with patch(f"{_R}.detect_country", return_value="US"), \
     patch(f"{_R}.get_entry", return_value=BOTH), \
     patch(f"{_R}.get_voice_country_map", return_value={"US": BOTH}):
    r = _resolve("+14155551234", "male")
chk("P1_m_source",    r.source,           SOURCE_COUNTRY_MAP)
chk("P1_m_voice_id",  r.voice_id,         "M_ID")

# ═════════════════════════════════════════════════════════════════════════════
# 4. P2 — fallback country
# ═════════════════════════════════════════════════════════════════════════════
_section("4. P2 — fallback country")

AU  = _entry(female=None, male="M_AU", accent="AU", fallback="US")
USF = _entry(female="F_US", male="M_US", accent="US")

def _side_effect_au_us(code):
    return {"AU": AU, "US": USF}.get(code)

# 4a. Successful fallback: AU female → US Sarah
with patch(f"{_R}.detect_country", return_value="AU"), \
     patch(f"{_R}.get_entry", side_effect=_side_effect_au_us), \
     patch(f"{_R}.get_voice_country_map", return_value={"AU": AU, "US": USF}):
    r = _resolve("+61412345678", "female")
chk("P2_a_source",          r.source,           SOURCE_COUNTRY_MAP_FALLBACK)
chk("P2_a_voice_id",        r.voice_id,         "F_US")
chk("P2_a_country",         r.country_detected, "AU")   # country stays AU on fallback

# 4b. Fallback entry itself has null voice → SOURCE_UNRESOLVED
NULL_FB = _entry(female=None, male=None, accent="ZZ")

def _side_effect_null_fb(code):
    return {"AU": AU, "US": NULL_FB}.get(code)

with patch(f"{_R}.detect_country", return_value="AU"), \
     patch(f"{_R}.get_entry", side_effect=_side_effect_null_fb), \
     patch(f"{_R}.get_voice_country_map", return_value={"AU": AU}):
    r = _resolve("+61412345678", "female")
chk("P2_b_null_fb_unresolved",  r.source,   SOURCE_UNRESOLVED)
chk_none("P2_b_null_fb_voice",  r.voice_id)

# 4c. Fallback key does not exist in map → SOURCE_UNRESOLVED
def _side_effect_missing_fb(code):
    return {"AU": AU}.get(code)   # "US" key absent

with patch(f"{_R}.detect_country", return_value="AU"), \
     patch(f"{_R}.get_entry", side_effect=_side_effect_missing_fb), \
     patch(f"{_R}.get_voice_country_map", return_value={"AU": AU}):
    r = _resolve("+61412345678", "female")
chk("P2_c_missing_fb_unresolved", r.source, SOURCE_UNRESOLVED)

# 4d. P1 male native hit (AU male) — no fallback needed
with patch(f"{_R}.detect_country", return_value="AU"), \
     patch(f"{_R}.get_entry", side_effect=_side_effect_au_us), \
     patch(f"{_R}.get_voice_country_map", return_value={"AU": AU, "US": USF}):
    r = _resolve("+61412345678", "male")
chk("P2_d_au_male_p1",     r.source,   SOURCE_COUNTRY_MAP)
chk("P2_d_au_male_voice",  r.voice_id, "M_AU")

# ═════════════════════════════════════════════════════════════════════════════
# 5. P4 — all unresolved paths
# ═════════════════════════════════════════════════════════════════════════════
_section("5. P4 — unresolved paths")

# 5a. Empty map → map_not_configured
with patch(f"{_R}.get_voice_country_map", return_value={}):
    r = _resolve("+14155551234", "female")
chk("P4_empty_map_source",      r.source,   SOURCE_UNRESOLVED)
chk_none("P4_empty_map_voice",  r.voice_id)

# 5b. Country detection returns None → country_unknown
with patch(f"{_R}.detect_country", return_value=None), \
     patch(f"{_R}.get_voice_country_map", return_value={"US": BOTH}):
    r = _resolve("+14155551234", "female")
chk("P4_country_unknown_source",    r.source,           SOURCE_UNRESOLVED)
chk_none("P4_country_unknown_voice", r.voice_id)
chk_none("P4_country_unknown_cdet", r.country_detected)

# 5c. Country detected but not in map → country_not_in_map
with patch(f"{_R}.detect_country", return_value="ZZ"), \
     patch(f"{_R}.get_entry", return_value=None), \
     patch(f"{_R}.get_voice_country_map", return_value={"US": BOTH}):
    r = _resolve("+99912345678", "female")
chk("P4_not_in_map_source",     r.source,           SOURCE_UNRESOLVED)
chk("P4_not_in_map_country",    r.country_detected, "ZZ")
chk_none("P4_not_in_map_voice", r.voice_id)

# 5d. Country in map, null voice, no fallback key → no_map_voice
NO_VOICE = _entry(female=None, male=None, accent="XY")
with patch(f"{_R}.detect_country", return_value="XY"), \
     patch(f"{_R}.get_entry", return_value=NO_VOICE), \
     patch(f"{_R}.get_voice_country_map", return_value={"XY": NO_VOICE}):
    r = _resolve("+99912345678", "female")
chk("P4_no_voice_no_fb_source",     r.source, SOURCE_UNRESOLVED)
chk_none("P4_no_voice_no_fb_voice", r.voice_id)

# ═════════════════════════════════════════════════════════════════════════════
# 6. Gender normalisation
# ═════════════════════════════════════════════════════════════════════════════
_section("6. Gender normalisation")


def _rg(gender_arg):
    with patch(f"{_R}.detect_country", return_value="US"), \
         patch(f"{_R}.get_entry", return_value=BOTH), \
         patch(f"{_R}.get_voice_country_map", return_value={"US": BOTH}):
        return _resolve("+14155551234", gender=gender_arg)


chk("gender_female_lc",             _rg("female").voice_id, "F_ID")
chk("gender_male_lc",               _rg("male").voice_id,   "M_ID")
chk("gender_FEMALE_uc",             _rg("FEMALE").voice_id, "F_ID")
chk("gender_MALE_uc",               _rg("MALE").voice_id,   "M_ID")
chk("gender_None_defaults_female",  _rg(None).voice_id,     "F_ID")    # default=female
chk("gender_invalid_default_female", _rg("other").voice_id, "F_ID")    # falls back to default

# ═════════════════════════════════════════════════════════════════════════════
# 7. Provider gating
# ═════════════════════════════════════════════════════════════════════════════
_section("7. Provider gating")

# Non-EL provider → immediately unresolved (no map lookup)
r = _resolve("+14155551234", "female", provider="openai")
chk("openai_provider_unresolved",   r.source,   SOURCE_UNRESOLVED)
chk_none("openai_provider_voice",   r.voice_id)

r = _resolve("+14155551234", "female", provider="azure")
chk("azure_provider_unresolved",    r.source,   SOURCE_UNRESOLVED)

# EL provider explicit → resolves normally
with patch(f"{_R}.detect_country", return_value="US"), \
     patch(f"{_R}.get_entry", return_value=BOTH), \
     patch(f"{_R}.get_voice_country_map", return_value={"US": BOTH}):
    r = _resolve("+14155551234", "female", provider="elevenlabs")
chk("el_explicit_resolves",         r.source, SOURCE_COUNTRY_MAP)

# None provider defaults to EL → resolves normally
with patch(f"{_R}.detect_country", return_value="US"), \
     patch(f"{_R}.get_entry", return_value=BOTH), \
     patch(f"{_R}.get_voice_country_map", return_value={"US": BOTH}):
    r = _resolve("+14155551234", "female", provider=None)
chk("none_provider_defaults_el",    r.source, SOURCE_COUNTRY_MAP)

# ═════════════════════════════════════════════════════════════════════════════
# 8. Exception safety — resolver NEVER raises
# ═════════════════════════════════════════════════════════════════════════════
_section("8. Exception safety — resolver never raises")

# 8a. Exception in detect_country
with patch(f"{_R}.get_voice_country_map", return_value={"US": BOTH}), \
     patch(f"{_R}.detect_country", side_effect=RuntimeError("network timeout")):
    try:
        r = _resolve("+14155551234", "female")
        chk("exc_in_detect_source",   r.source, SOURCE_UNRESOLVED)
        _ok("exc_in_detect_no_raise")
    except Exception as exc:
        _fail("exc_in_detect_no_raise", str(exc))

# 8b. Exception in get_entry
with patch(f"{_R}.get_voice_country_map", return_value={"US": BOTH}), \
     patch(f"{_R}.detect_country", return_value="US"), \
     patch(f"{_R}.get_entry", side_effect=RuntimeError("db exploded")):
    try:
        r = _resolve("+14155551234", "female")
        chk("exc_in_get_entry_source",  r.source, SOURCE_UNRESOLVED)
        _ok("exc_in_get_entry_no_raise")
    except Exception as exc:
        _fail("exc_in_get_entry_no_raise", str(exc))

# 8c. Exception in get_voice_country_map
with patch(f"{_R}.get_voice_country_map", side_effect=RuntimeError("redis down")):
    try:
        r = _resolve("+14155551234", "female")
        chk("exc_in_get_map_source",    r.source, SOURCE_UNRESOLVED)
        _ok("exc_in_get_map_no_raise")
    except Exception as exc:
        _fail("exc_in_get_map_no_raise", str(exc))

# ═════════════════════════════════════════════════════════════════════════════
# 9. Backward compatibility
# ═════════════════════════════════════════════════════════════════════════════
_section("9. Backward compatibility")

# 9a. Empty map → existing ELEVENLABS_VOICE_ID behaviour preserved
#     (caller in service.py uses ELEVENLABS_VOICE_ID when voice_id is None)
with patch(f"{_R}.get_voice_country_map", return_value={}):
    r = _resolve("+14155551234", "female")
chk("bc_empty_map_unresolved",      r.source,   SOURCE_UNRESOLVED)
chk_none("bc_empty_map_no_voice",   r.voice_id)

# 9b. Resolver returns voice_id when properly configured
#     (service.py guard `not effective_voice_id` means: if playbook sets voice_id,
#      resolver is never called — tested here by verifying resolver WOULD return a
#      voice_id so the guard logic is meaningful)
with patch(f"{_R}.detect_country", return_value="US"), \
     patch(f"{_R}.get_entry", return_value=BOTH), \
     patch(f"{_R}.get_voice_country_map", return_value={"US": BOTH}):
    r = _resolve("+14155551234", "female")
chk_true("bc_resolver_returns_voice_when_called", r.voice_id is not None)

# 9c. VoiceResolution with voice_id=None is falsy (consistent with service.py check)
empty_r = VoiceResolution()
chk_true("bc_unresolved_voice_id_is_None", empty_r.voice_id is None)

# ═════════════════════════════════════════════════════════════════════════════
# 10. Production map smoke test — real phone numbers, no mocks
# ═════════════════════════════════════════════════════════════════════════════
_section("10. Production map smoke test — real phone numbers")

# (number, gender, expected_source, expected_voice_id, expected_country)
SMOKE = [
    ("+14155551234",  "female", SOURCE_COUNTRY_MAP,          "EXAVITQu4vr4xnSDxMaL", "US"),
    ("+14155551234",  "male",   SOURCE_COUNTRY_MAP,          "nPczCjzI2devNBz1zQrb", "US"),
    ("+442071234567", "female", SOURCE_COUNTRY_MAP,          "Xb7hH8MSUJpSbSDYk0k2", "GB"),
    ("+442071234567", "male",   SOURCE_COUNTRY_MAP,          "JBFqnCBsd6RMkjVDRZzb", "GB"),
    ("+61412345678",  "male",   SOURCE_COUNTRY_MAP,          "IKne3meq5aSn9XLyUdCD", "AU"),
    ("+61412345678",  "female", SOURCE_COUNTRY_MAP_FALLBACK, "EXAVITQu4vr4xnSDxMaL", "AU"),
    ("+16135551234",  "female", SOURCE_COUNTRY_MAP_FALLBACK, "EXAVITQu4vr4xnSDxMaL", "CA"),
    ("+16135551234",  "male",   SOURCE_COUNTRY_MAP_FALLBACK, "nPczCjzI2devNBz1zQrb", "CA"),
    ("+919876543210", "female", SOURCE_COUNTRY_MAP_FALLBACK, "EXAVITQu4vr4xnSDxMaL", "IN"),
    ("+919876543210", "male",   SOURCE_COUNTRY_MAP_FALLBACK, "nPczCjzI2devNBz1zQrb", "IN"),
    ("+998901234567", "female", SOURCE_UNRESOLVED,           None,                   "UZ"),
]

for number, gender, exp_src, exp_vid, exp_country in SMOKE:
    label = f"{exp_country}_{gender}"
    r = _resolve(number, gender)
    chk(f"smoke_{label}_source",    r.source,           exp_src)
    chk(f"smoke_{label}_voice_id",  r.voice_id,         exp_vid)
    chk(f"smoke_{label}_country",   r.country_detected, exp_country)

# ─────────────────────────────────────────────────────────────────────────────
# Summary
# ─────────────────────────────────────────────────────────────────────────────
total = _PASS + _FAIL
print(f"\n{SEP}")
if _FAIL == 0:
    print(f"  PHASE 5 RESULT: {_PASS}/{total} passed  OK")
else:
    print(f"  PHASE 5 RESULT: {_PASS}/{total} passed  ({_FAIL} FAILED)")
print(SEP)
sys.exit(1 if _FAIL else 0)

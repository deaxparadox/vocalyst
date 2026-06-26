#!/usr/bin/env python3
"""Unit tests for the curated voice registry (US / UK / AU)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_BACKEND = Path(__file__).resolve().parents[1]
if str(REPO_BACKEND) not in sys.path:
    sys.path.insert(0, str(REPO_BACKEND))

from modules.tts import voice_registry as vr


def test_accent_constants() -> None:
    # ALL_ACCENTS drives the UI dropdown — intentionally US + UK only.
    assert vr.ALL_ACCENTS == ("US", "UK")
    assert "Australian" not in vr.ALL_ACCENTS
    assert "Indian" not in vr.ALL_ACCENTS
    # ACCENT_AU exists for filtering / country-map routing but not the dropdown.
    assert vr.ACCENT_AU == "AU"
    print("OK test_accent_constants")


def test_us_female_voices() -> None:
    names = sorted(v.name for v in vr.list_voices(gender="female", accent="US"))
    assert names == ["Jessica", "Matilda", "Sarah"], names
    print("OK test_us_female_voices")


def test_us_male_voices() -> None:
    names = sorted(v.name for v in vr.list_voices(gender="male", accent="US"))
    assert names == ["Arthur", "Brian", "Callum"], names
    print("OK test_us_male_voices")


def test_uk_female_voices() -> None:
    names = sorted(v.name for v in vr.list_voices(gender="female", accent="UK"))
    assert names == ["Bella", "Charlotte", "Emma", "Rachel", "Sophie"], names
    print("OK test_uk_female_voices")


def test_uk_male_voices() -> None:
    names = sorted(v.name for v in vr.list_voices(gender="male", accent="UK"))
    assert names == ["Adam", "Daniel", "George", "Josh"], names
    print("OK test_uk_male_voices")


def test_au_male_voices() -> None:
    names = sorted(v.name for v in vr.list_voices(gender="male", accent="AU"))
    assert names == ["Charlie"], names
    print("OK test_au_male_voices")


def test_au_female_voices() -> None:
    # No AU female available — intentional gap; fallback configured in country map.
    names = vr.list_voices(gender="female", accent="AU")
    assert names == [], names
    print("OK test_au_female_voices")


def test_no_voices_for_unknown_accent() -> None:
    assert vr.list_voices(gender="male", accent="Australian") == []
    assert vr.list_voices(gender="female", accent="IN") == []
    assert vr.list_voices(gender="male", accent="CA") == []
    print("OK test_no_voices_for_unknown_accent")


def test_get_voice_by_id() -> None:
    # Rachel is now UK (was incorrectly US before the audit).
    rachel = vr.get_voice("elevenlabs", "lcMyyd2HUfFzxdCaC4Ta")
    assert rachel is not None
    assert rachel.name == "Rachel"
    assert rachel.accent == "UK", f"expected UK, got {rachel.accent}"

    # George remains UK, unchanged.
    george = vr.get_voice("elevenlabs", "JBFqnCBsd6RMkjVDRZzb")
    assert george is not None
    assert george.name == "George"
    assert george.accent == "UK"

    # Charlotte replaced the stale ID; verify new ID works.
    charlotte = vr.get_voice("elevenlabs", "QrjqRcZWGRzghe6ZPmh2")
    assert charlotte is not None
    assert charlotte.name == "Charlotte"
    assert charlotte.accent == "UK"

    # Charlie is the only AU voice.
    charlie = vr.get_voice("elevenlabs", "IKne3meq5aSn9XLyUdCD")
    assert charlie is not None
    assert charlie.name == "Charlie"
    assert charlie.accent == "AU"

    # Stale Charlotte ID must no longer resolve.
    stale = vr.get_voice("elevenlabs", "XB0fDUnXU5powFXDhCwa")
    assert stale is None, f"stale ID should not resolve, got {stale}"

    print("OK test_get_voice_by_id")


def test_total_voice_count() -> None:
    all_voices = vr.list_voices()
    assert len(all_voices) == 16, f"expected 16 registry voices, got {len(all_voices)}"
    print("OK test_total_voice_count")


def test_no_duplicate_ids() -> None:
    all_voices = vr.list_voices()
    ids = [v.voice_id for v in all_voices]
    assert len(ids) == len(set(ids)), "duplicate voice_id detected in registry"
    print("OK test_no_duplicate_ids")


def main() -> int:
    tests = [
        test_accent_constants,
        test_us_female_voices,
        test_us_male_voices,
        test_uk_female_voices,
        test_uk_male_voices,
        test_au_male_voices,
        test_au_female_voices,
        test_no_voices_for_unknown_accent,
        test_get_voice_by_id,
        test_total_voice_count,
        test_no_duplicate_ids,
    ]
    failed = 0
    for t in tests:
        try:
            t()
        except Exception as exc:
            failed += 1
            print(f"FAIL {t.__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

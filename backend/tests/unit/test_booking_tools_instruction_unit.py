"""The tools-mode system instruction must anchor TODAY's date and demand a
verbatim start_iso — the live call booked into year 2023 because the model was
never told the current date and fabricated the timestamp (Increment 2 bugfix)."""

from __future__ import annotations

from datetime import date

from modules.ai.service import _booking_tools_instruction


def test_instruction_anchors_todays_date_and_year():
    txt = _booking_tools_instruction(
        tz="Asia/Kolkata", confirm_tz=False, today=date(2026, 6, 23)
    )
    assert "2026-06-23" in txt
    assert "2026" in txt


def test_instruction_requires_verbatim_start_iso():
    txt = _booking_tools_instruction(
        tz="Asia/Kolkata", confirm_tz=False, today=date(2026, 6, 23)
    ).lower()
    assert "start_iso" in txt
    assert "exact" in txt or "verbatim" in txt

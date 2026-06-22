"""Unit tests for the LLM booking tools executor (ADR 0001 / spec)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from modules.ai.booking_state import PHASE_BOOKED, BookingState
from modules.ai.booking_tools import (
    BOOKING_TOOLS,
    BookingToolContext,
    BookingToolExecutor,
)
from modules.calendar.schema import BookedEvent, FreeSlot

ORG_ID = uuid.uuid4()


class _FakeMem:
    """In-memory BookingMemory stand-in."""

    def __init__(self) -> None:
        self._store: dict[str, BookingState] = {}

    async def get(self, call_id: str) -> BookingState:
        return self._store.get(call_id) or BookingState(call_id=call_id)

    async def save(self, call_id: str, state: BookingState) -> None:
        self._store[call_id] = state


def _ctx(**kw) -> BookingToolContext:
    defaults = dict(
        call_id="tool-call-1",
        org_id=ORG_ID,
        lead_email="lead@example.com",
        lead_name="Test Lead",
        timezone="UTC",
        duration_minutes=30,
    )
    defaults.update(kw)
    return BookingToolContext(**defaults)


def _slot(start: datetime) -> FreeSlot:
    return FreeSlot(
        start=start,
        end=start + timedelta(minutes=30),
        start_display=start.strftime("%I:%M %p, %B %d"),
        duration_minutes=30,
    )


def _future(hours: int = 48) -> datetime:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).replace(
        minute=0, second=0, microsecond=0
    )


def _make_exec(cal: MagicMock | None = None):
    cal = cal or MagicMock()
    return BookingToolExecutor(calendar_svc=cal, booking_memory=_FakeMem()), cal


def test_tool_schemas_are_well_formed():
    names = {t["function"]["name"] for t in BOOKING_TOOLS}
    assert names == {"check_availability", "book_meeting", "end_call"}
    for t in BOOKING_TOOLS:
        assert t["type"] == "function"
        assert "parameters" in t["function"]


@pytest.mark.asyncio
async def test_check_availability_returns_offered_slots():
    cal = MagicMock()
    start = _future()
    cal.get_free_slots = AsyncMock(return_value=[_slot(start)])
    ex, _ = _make_exec(cal)
    out = await ex.run("check_availability", {"date": start.date().isoformat()}, _ctx())
    assert out.payload["slots"]
    assert out.payload["slots"][0]["start_iso"] == start.isoformat()


@pytest.mark.asyncio
async def test_check_availability_looks_ahead_when_empty():
    cal = MagicMock()
    start = _future()
    cal.get_free_slots = AsyncMock(side_effect=[[], [_slot(start)]])
    ex, _ = _make_exec(cal)
    out = await ex.run("check_availability", {}, _ctx())
    assert cal.get_free_slots.await_count >= 2
    assert out.payload["slots"][0]["start_iso"] == start.isoformat()


@pytest.mark.asyncio
async def test_book_meeting_rejects_unoffered_slot():
    ex, cal = _make_exec()
    # No check_availability first → nothing offered.
    out = await ex.run("book_meeting", {"start_iso": _future().isoformat()}, _ctx())
    assert out.payload["booked"] is False
    assert out.payload["reason"] == "slot_not_offered"
    cal.book_meeting.assert_not_called() if hasattr(cal, "book_meeting") else None


@pytest.mark.asyncio
async def test_book_meeting_rejects_missing_email():
    cal = MagicMock()
    start = _future()
    cal.get_free_slots = AsyncMock(return_value=[_slot(start)])
    ex, _ = _make_exec(cal)
    ctx = _ctx(lead_email="")  # no email on file
    await ex.run("check_availability", {}, ctx)
    out = await ex.run("book_meeting", {"start_iso": start.isoformat()}, ctx)
    assert out.payload["booked"] is False
    assert out.payload["reason"] == "missing_email"


@pytest.mark.asyncio
async def test_book_meeting_rejects_past_or_too_soon():
    cal = MagicMock()
    soon = (datetime.now(timezone.utc) + timedelta(minutes=5)).replace(microsecond=0)
    cal.get_free_slots = AsyncMock(return_value=[_slot(soon)])
    ex, _ = _make_exec(cal)
    ctx = _ctx()
    await ex.run("check_availability", {}, ctx)
    out = await ex.run("book_meeting", {"start_iso": soon.isoformat()}, ctx)
    assert out.payload["booked"] is False
    assert out.payload["reason"] == "slot_in_past_or_too_soon"


@pytest.mark.asyncio
async def test_book_meeting_happy_path_books_and_reports_email():
    cal = MagicMock()
    start = _future()
    cal.get_free_slots = AsyncMock(return_value=[_slot(start)])
    cal.is_slot_available = AsyncMock(return_value=True)
    cal.book_meeting = AsyncMock(
        return_value=BookedEvent(
            event_id="evt-1",
            meet_link="https://meet.google.com/abc",
            html_link="https://calendar.google.com/e/abc",
            start_iso=start.isoformat(),
            end_iso=(start + timedelta(minutes=30)).isoformat(),
            start_display=start.strftime("%I:%M %p, %B %d"),
            title="Meeting",
        )
    )
    ex, _ = _make_exec(cal)
    ctx = _ctx()
    await ex.run("check_availability", {}, ctx)
    with patch(
        "common.email.meeting_confirmation.send_meeting_confirmation",
        AsyncMock(return_value=True),
    ), patch("database.session.SessionLocal", MagicMock()):
        out = await ex.run("book_meeting", {"start_iso": start.isoformat()}, ctx)
    assert out.payload["booked"] is True
    assert out.payload["email_sent"] is True
    assert out.meeting_booked is True
    cal.book_meeting.assert_awaited_once()


@pytest.mark.asyncio
async def test_book_meeting_rejects_when_slot_taken():
    cal = MagicMock()
    start = _future()
    cal.get_free_slots = AsyncMock(return_value=[_slot(start)])
    cal.is_slot_available = AsyncMock(return_value=False)  # taken since offered
    cal.book_meeting = AsyncMock()
    ex, _ = _make_exec(cal)
    ctx = _ctx()
    await ex.run("check_availability", {}, ctx)
    out = await ex.run("book_meeting", {"start_iso": start.isoformat()}, ctx)
    assert out.payload["booked"] is False
    assert out.payload["reason"] == "slot_taken"
    cal.book_meeting.assert_not_called()


@pytest.mark.asyncio
async def test_end_call_signals_orchestrator():
    ex, _ = _make_exec()
    out = await ex.run("end_call", {"reason": "done"}, _ctx())
    assert out.end_call is True


@pytest.mark.asyncio
async def test_calendar_error_degrades_gracefully():
    from modules.calendar.exceptions import CalendarAuthError

    cal = MagicMock()
    cal.get_free_slots = AsyncMock(side_effect=CalendarAuthError("token expired"))
    ex, _ = _make_exec(cal)
    out = await ex.run("check_availability", {}, _ctx())
    assert out.payload.get("error") == "calendar_unavailable"

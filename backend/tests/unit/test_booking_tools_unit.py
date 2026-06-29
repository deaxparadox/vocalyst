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
    assert names == {"check_availability", "check_slot", "book_meeting", "end_call"}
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


# ---------------------------------------------------------------------------
# check_slot tests
# ---------------------------------------------------------------------------

def _biz_future() -> datetime:
    """Future datetime guaranteed within 09:00–18:00 UTC — avoids business-hours rejection."""
    return (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )


@pytest.mark.asyncio
async def test_check_slot_available_stores_in_suggested_slots():
    cal = MagicMock()
    start = _biz_future()
    cal.is_slot_available = AsyncMock(return_value=True)
    ex, _ = _make_exec(cal)
    ctx = _ctx(timezone="UTC")
    out = await ex.run("check_slot", {"start_iso": start.isoformat()}, ctx)
    assert out.payload["available"] is True
    assert out.payload["start_iso"] == start.isoformat()
    # Slot must be stored so book_meeting's gate accepts it.
    state = await ex._mem.get(ctx.call_id)
    assert len(state.suggested_slots) == 1
    assert state.suggested_slots[0]["start"] == start.isoformat()


@pytest.mark.asyncio
async def test_check_slot_then_book_succeeds():
    """Full prospect-led flow: check_slot → book_meeting with no check_availability."""
    cal = MagicMock()
    start = _biz_future()
    cal.is_slot_available = AsyncMock(return_value=True)
    cal.book_meeting = AsyncMock(
        return_value=BookedEvent(
            event_id="evt-2",
            meet_link="https://meet.google.com/xyz",
            html_link="https://calendar.google.com/e/xyz",
            start_iso=start.isoformat(),
            end_iso=(start + timedelta(minutes=30)).isoformat(),
            start_display=start.strftime("%I:%M %p, %B %d"),
            title="Meeting",
        )
    )
    ex, _ = _make_exec(cal)
    ctx = _ctx(timezone="UTC")
    await ex.run("check_slot", {"start_iso": start.isoformat()}, ctx)
    with patch(
        "common.email.meeting_confirmation.send_meeting_confirmation",
        AsyncMock(return_value=True),
    ), patch("database.session.SessionLocal", MagicMock()):
        out = await ex.run("book_meeting", {"start_iso": start.isoformat()}, ctx)
    assert out.payload["booked"] is True
    assert out.meeting_booked is True
    cal.book_meeting.assert_awaited_once()


@pytest.mark.asyncio
async def test_check_slot_busy_returns_false_and_does_not_store():
    cal = MagicMock()
    start = _biz_future()
    cal.is_slot_available = AsyncMock(return_value=False)
    ex, _ = _make_exec(cal)
    ctx = _ctx(timezone="UTC")
    out = await ex.run("check_slot", {"start_iso": start.isoformat()}, ctx)
    assert out.payload["available"] is False
    assert out.payload["reason"] == "slot_busy"
    # Slot must NOT be stored — book_meeting must still reject it.
    state = await ex._mem.get(ctx.call_id)
    assert state.suggested_slots == []


@pytest.mark.asyncio
async def test_check_slot_rejects_past_time():
    cal = MagicMock()
    past = datetime.now(timezone.utc) - timedelta(hours=2)
    ex, _ = _make_exec(cal)
    out = await ex.run("check_slot", {"start_iso": past.isoformat()}, _ctx())
    assert out.payload["available"] is False
    assert out.payload["reason"] == "too_soon"


@pytest.mark.asyncio
async def test_check_slot_rejects_too_soon():
    cal = MagicMock()
    soon = datetime.now(timezone.utc) + timedelta(minutes=5)
    ex, _ = _make_exec(cal)
    out = await ex.run("check_slot", {"start_iso": soon.isoformat()}, _ctx())
    assert out.payload["available"] is False
    assert out.payload["reason"] == "too_soon"


@pytest.mark.asyncio
async def test_check_slot_rejects_outside_business_hours():
    cal = MagicMock()
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date()
    evening = datetime(tomorrow.year, tomorrow.month, tomorrow.day, 20, 0, tzinfo=timezone.utc)
    ex, _ = _make_exec(cal)
    ctx = _ctx(timezone="UTC")
    out = await ex.run("check_slot", {"start_iso": evening.isoformat()}, ctx)
    assert out.payload["available"] is False
    assert out.payload["reason"] == "outside_business_hours"


@pytest.mark.asyncio
async def test_check_slot_unparseable():
    ex, _ = _make_exec()
    out = await ex.run("check_slot", {"start_iso": "not-a-date"}, _ctx())
    assert out.payload["available"] is False
    assert out.payload["reason"] == "unparseable_time"


@pytest.mark.asyncio
async def test_check_slot_calendar_error_degrades_gracefully():
    from modules.calendar.exceptions import CalendarAPIError

    cal = MagicMock()
    start = _biz_future()
    cal.is_slot_available = AsyncMock(side_effect=CalendarAPIError("timeout"))
    ex, _ = _make_exec(cal)
    out = await ex.run("check_slot", {"start_iso": start.isoformat()}, _ctx())
    assert out.payload.get("error") == "calendar_unavailable"

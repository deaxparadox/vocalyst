"""Tests for booking/email workflow fixes (hallucination guards, intent, same-utterance slot)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from modules.ai.booking_handler import (
    BookingHandler,
    BookingTurnResult,
    _is_deferral,
    _wants_options,
)
from modules.ai.booking_intents import (
    SlotPreference,
    _regex_booking_intent,
    _strip_json_fences,
    detect_booking_intent,
)
from modules.ai.booking_state import (
    PHASE_ASKING_TIME,
    PHASE_BOOKED,
    PHASE_CONFIRMING,
    PHASE_FAILED,
    PHASE_SUGGESTING,
    BookingState,
)
from modules.ai.conversation_flow import (
    claims_booking_success,
    sanitize_hallucinated_claims,
)
from modules.calendar.schema import BookedEvent, FreeSlot

ORG_ID = uuid.uuid4()
CALL_ID = "replay-call-001"


def _make_state(**kwargs) -> BookingState:
    defaults = dict(
        phase="idle",
        lead_email="lead@example.com",
        lead_name="Test Lead",
        org_id=str(ORG_ID),
        call_id=CALL_ID,
        timezone="UTC",
        duration_minutes=30,
    )
    defaults.update(kwargs)
    return BookingState(**defaults)


def _make_handler(state: BookingState | None = None) -> tuple[BookingHandler, MagicMock, AsyncMock]:
    cal = MagicMock()
    cal.get_integration = MagicMock(return_value=MagicMock())
    cal.is_slot_available = AsyncMock(return_value=True)
    cal.book_meeting = AsyncMock(
        return_value=BookedEvent(
            event_id="evt-1",
            meet_link="https://meet.google.com/abc",
            html_link="https://calendar.google.com/event",
            start_iso="2026-06-18T11:00:00+00:00",
            end_iso="2026-06-18T11:30:00+00:00",
            start_display="11:00 AM, June 18",
            title="Meeting",
        )
    )
    mem = AsyncMock()
    mem.get = AsyncMock(return_value=state or _make_state())
    mem.save = AsyncMock()
    openai = MagicMock()
    handler = BookingHandler(calendar_svc=cal, booking_memory=mem, openai_client=openai)
    return handler, cal, mem


# ---------------------------------------------------------------------------
# Intent detection
# ---------------------------------------------------------------------------


def test_strip_json_fences():
    raw = '```json\n{"intent": "book"}\n```'
    assert json.loads(_strip_json_fences(raw)) == {"intent": "book"}


def test_regex_booking_intent_patterns():
    assert _regex_booking_intent("We can meet tomorrow at 11 AM")
    assert _regex_booking_intent("Let's schedule a meeting next week")
    assert _regex_booking_intent("please book the meeting")
    assert not _regex_booking_intent("What does your product do?")


@pytest.mark.asyncio
async def test_detect_booking_intent_fenced_json():
    openai = MagicMock()
    openai.complete = AsyncMock(
        return_value=MagicMock(text='```json\n{"intent": "book"}\n```')
    )
    intent = await detect_booking_intent(
        "book a meeting", openai, call_id=CALL_ID
    )
    assert intent == "book"


@pytest.mark.asyncio
async def test_detect_booking_intent_regex_fallback_on_llm_error():
    openai = MagicMock()
    openai.complete = AsyncMock(side_effect=RuntimeError("timeout"))
    intent = await detect_booking_intent(
        "We can meet tomorrow at 11 AM", openai, call_id=CALL_ID
    )
    assert intent == "book"


@pytest.mark.asyncio
async def test_detect_booking_intent_regex_fallback_on_llm_none():
    openai = MagicMock()
    openai.complete = AsyncMock(
        return_value=MagicMock(text='{"intent": "none"}')
    )
    intent = await detect_booking_intent(
        "let's meet tomorrow at 11", openai, call_id=CALL_ID
    )
    assert intent == "book"


# ---------------------------------------------------------------------------
# Same-utterance slot + silent failure fixes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_idle_same_utterance_intent_and_slot():
    """User names a time in the same turn as booking intent."""
    handler, cal, _mem = _make_handler()
    slot = SlotPreference(
        type="specific",
        parsed_dt="2026-06-18T11:00:00+00:00",
        raw="tomorrow at 11 AM",
        confidence=0.9,
    )
    async def _mock_send_confirmation(state, _event):
        state.email_sent_success = True
        return True

    with (
        patch(
            "modules.ai.booking_handler.detect_booking_intent",
            AsyncMock(return_value="book"),
        ),
        patch(
            "modules.ai.booking_handler.extract_slot_preference",
            AsyncMock(return_value=slot),
        ),
        patch.object(
            handler, "_send_confirmation", AsyncMock(side_effect=_mock_send_confirmation)
        ),
        patch.object(handler, "_log_activity", AsyncMock()),
    ):
        result = await handler.process_turn(
            call_id=CALL_ID,
            user_text="We can meet tomorrow at 11 AM",
            agent_text="",
            org_id=ORG_ID,
            lead_id=None,
            lead_email="lead@example.com",
            lead_name="Test Lead",
            timezone="UTC",
        )

    assert result.consumed
    assert result.meeting_booked
    assert result.calendar_success
    assert "Your meeting has been booked" in (result.speak_override or "")
    cal.book_meeting.assert_awaited_once()


@pytest.mark.asyncio
async def test_missing_org_id_returns_explicit_error():
    handler, _cal, _mem = _make_handler()
    result = await handler.process_turn(
        call_id=CALL_ID,
        user_text="We can meet tomorrow at 11 AM",
        agent_text="",
        org_id=None,
        lead_id=None,
        lead_email="lead@example.com",
        lead_name="Test Lead",
    )
    assert result.consumed
    assert "calendar system is unavailable" in (result.speak_override or "")


@pytest.mark.asyncio
async def test_calendar_check_failure_returns_explicit_error():
    handler, cal, _mem = _make_handler()
    cal.get_integration = MagicMock(side_effect=RuntimeError("db down"))
    with patch(
        "modules.ai.booking_handler.detect_booking_intent",
        AsyncMock(return_value="book"),
    ):
        result = await handler.process_turn(
            call_id=CALL_ID,
            user_text="We can meet tomorrow at 11 AM",
            agent_text="",
            org_id=ORG_ID,
            lead_id=None,
            lead_email="lead@example.com",
            lead_name="Test Lead",
        )
    assert result.consumed
    assert "calendar system is unavailable" in (result.speak_override or "")


# ---------------------------------------------------------------------------
# Transcript replay — corrected behavior vs original bug report
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_transcript_replay_hallucination_and_booking():
    """Replay the reported production scenario with corrected behavior."""

    user_turn = "We can meet tomorrow at 11 AM"
    llm_hallucination = (
        "That works perfectly. I\u2019ll schedule our call for tomorrow at 11 AM."
    )
    email_hallucination = "I\u2019ll send a confirmation email right away."

    # Turn 1: LLM reply is sanitized before it would be spoken
    sanitized = sanitize_hallucinated_claims(
        llm_hallucination,
        calendar_booked=False,
        email_sent=False,
    )
    assert sanitized != llm_hallucination
    assert not claims_booking_success(sanitized)
    assert "Which option" in sanitized

    sanitized_email = sanitize_hallucinated_claims(
        email_hallucination,
        calendar_booked=False,
        email_sent=False,
    )
    assert sanitized_email != email_hallucination
    assert "Which option" in sanitized_email

    # Booking handler takes over and books with verified confirmation
    handler, cal, _mem = _make_handler()
    slot = SlotPreference(
        type="specific",
        parsed_dt="2026-06-18T11:00:00+00:00",
        raw="tomorrow at 11 AM",
    )
    async def _mock_send_confirmation(state, _event):
        state.email_sent_success = True
        return True

    with (
        patch(
            "modules.ai.booking_handler.detect_booking_intent",
            AsyncMock(return_value="book"),
        ),
        patch(
            "modules.ai.booking_handler.extract_slot_preference",
            AsyncMock(return_value=slot),
        ),
        patch.object(
            handler, "_send_confirmation", AsyncMock(side_effect=_mock_send_confirmation)
        ),
        patch.object(handler, "_log_activity", AsyncMock()),
    ):
        booking = await handler.process_turn(
            call_id=CALL_ID,
            user_text=user_turn,
            agent_text=llm_hallucination,
            org_id=ORG_ID,
            lead_id=None,
            lead_email="lead@example.com",
            lead_name="Lead",
        )

    assert booking.consumed
    assert booking.meeting_booked
    assert booking.calendar_success
    assert booking.email_success
    assert "Your meeting has been booked" in (booking.speak_override or "")
    assert "I\u2019ll schedule" not in (booking.speak_override or "")
    cal.book_meeting.assert_awaited_once()

    # After verified booking, truthful LLM claims are allowed
    post_book_reply = "Your meeting is booked for 11:00 AM, June 18."
    allowed = sanitize_hallucinated_claims(
        post_book_reply,
        calendar_booked=True,
        email_sent=True,
    )
    assert allowed == post_book_reply


@pytest.mark.asyncio
async def test_booking_calendar_success_email_failure_message():
    """Calendar booked but email failed — handler admits email trouble, not GPT."""
    handler, cal, _mem = _make_handler()
    slot = SlotPreference(
        type="specific",
        parsed_dt="2026-06-18T11:00:00+00:00",
        raw="tomorrow at 11 AM",
    )

    async def _mock_send_confirmation(state, _event):
        state.email_sent_success = False
        return False

    with (
        patch(
            "modules.ai.booking_handler.detect_booking_intent",
            AsyncMock(return_value="book"),
        ),
        patch(
            "modules.ai.booking_handler.extract_slot_preference",
            AsyncMock(return_value=slot),
        ),
        patch.object(
            handler, "_send_confirmation", AsyncMock(side_effect=_mock_send_confirmation)
        ),
        patch.object(handler, "_log_activity", AsyncMock()),
    ):
        result = await handler.process_turn(
            call_id=CALL_ID,
            user_text="We can meet tomorrow at 11 AM",
            agent_text="",
            org_id=ORG_ID,
            lead_id=None,
            lead_email="lead@example.com",
            lead_name="Lead",
        )

    assert result.meeting_booked
    assert result.calendar_success
    assert result.email_success is False
    assert "wasn't able to send the confirmation email" in (result.speak_override or "")
    cal.book_meeting.assert_awaited_once()
    """Handler confirmation text requires calendar_booked + email_sent_success."""

    state = _make_state(phase=PHASE_BOOKED, calendar_booked=True, email_sent_success=True)
    event = BookedEvent(
        event_id="e1",
        meet_link="https://meet.google.com/x",
        html_link="https://cal.google/x",
        start_iso="2026-06-18T11:00:00+00:00",
        end_iso="2026-06-18T11:30:00+00:00",
        start_display="11:00 AM, June 18",
        title="Meeting",
    )
    confirmation = f"Your meeting has been booked for {event.start_display}. "
    if state.email_sent_success:
        confirmation += "I've sent a calendar invitation with the Google Meet link to your email."

    assert "booked" in confirmation.lower()
    assert "sent" in confirmation.lower()

    # Without verified flags, sanitizer blocks claims
    blocked = sanitize_hallucinated_claims(
        confirmation, calendar_booked=False, email_sent=False
    )
    assert blocked != confirmation


# ---------------------------------------------------------------------------
# Loop-breaker + deferral handling (regression for call-a93db1f7)
#
# That call deadlocked: the prospect said "you can pick the earliest" and asked
# "what day and time are available?", and the handler replied "I didn't quite
# catch that. What day and time would you like to meet?" verbatim 5 times.
# ---------------------------------------------------------------------------


def test_booking_detectors_classify_transcript_phrases():
    # Availability / repeat requests — must surface real slots, not re-ask.
    assert _wants_options("Can you tell me what day and time are available?")
    assert _wants_options("Can you repeat?")
    assert _wants_options("Okay. Can you repeat it again? What are you saying?")
    # Deferrals — must let us pick a concrete slot.
    assert _is_deferral("You can pick the most earliest time.")
    assert _is_deferral("Anytime works for me.")
    assert _is_deferral("Any date. Earliest is fine.")
    # A real time choice must NOT be misread as either.
    assert not _wants_options("Tuesday at 3pm works")
    assert not _is_deferral("Tuesday at 3pm works")


@pytest.mark.asyncio
async def test_asking_time_escalates_instead_of_looping():
    """Repeated unparseable replies hand off to a human — never loop forever."""
    state = _make_state(phase=PHASE_ASKING_TIME)
    handler, cal, _mem = _make_handler(state)
    cal.get_free_slots = AsyncMock(return_value=[])  # no openings to offer
    last = None
    with patch(
        "modules.ai.booking_handler.extract_slot_preference",
        AsyncMock(return_value=SlotPreference(type="unclear", raw="huh")),
    ):
        for _ in range(4):
            last = await handler._handle_asking_time(state, user_text="uh, what?")
    assert state.phase == PHASE_FAILED
    assert "follow up" in (last.speak_override or "").lower()


@pytest.mark.asyncio
async def test_asking_time_offers_slots_when_asked_what_is_available():
    """'What times are available?' surfaces real openings, not 'I didn't catch that'."""
    state = _make_state(phase=PHASE_ASKING_TIME)
    handler, cal, _mem = _make_handler(state)
    cal.get_free_slots = AsyncMock(return_value=[])
    with patch(
        "modules.ai.booking_handler.extract_slot_preference",
        AsyncMock(return_value=SlotPreference(type="unclear", raw="")),
    ):
        result = await handler._handle_asking_time(
            state, user_text="Can you tell me what day and time are available?"
        )
    cal.get_free_slots.assert_awaited()  # we tried to fetch real availability
    assert result.consumed


@pytest.mark.asyncio
async def test_suggesting_deferral_books_earliest_slot():
    """'You can pick the earliest' books the first offered slot instead of resetting."""
    future = datetime(2030, 1, 1, 17, 0, tzinfo=timezone.utc).isoformat()
    later = datetime(2030, 1, 1, 17, 30, tzinfo=timezone.utc).isoformat()
    state = _make_state(
        phase=PHASE_SUGGESTING,
        suggested_slots=[
            {"start": future, "end": later, "start_display": "5:00 PM, Jan 1"},
            {"start": later, "end": later, "start_display": "5:30 PM, Jan 1"},
        ],
    )
    handler, cal, _mem = _make_handler(state)
    cal.is_slot_available = AsyncMock(return_value=True)
    captured = {}

    async def _fake_book(st, start):
        captured["start"] = start
        return BookingTurnResult(meeting_booked=True, consumed=True)

    handler._do_book = _fake_book  # type: ignore[assignment]
    result = await handler._handle_suggesting(
        state, user_text="You can pick the most earliest time."
    )
    assert result.meeting_booked
    assert captured["start"].isoformat() == future


@pytest.mark.asyncio
async def test_date_only_offers_slots_not_midnight_booking():
    """'The 25th' (date, no time) must offer that day's slots, never book midnight."""
    state = _make_state(phase=PHASE_ASKING_TIME)
    handler, cal, _mem = _make_handler(state)
    slot_start = datetime(2030, 6, 25, 10, 0, tzinfo=timezone.utc)
    cal.get_free_slots = AsyncMock(
        return_value=[
            FreeSlot(
                start=slot_start,
                end=slot_start + timedelta(minutes=30),
                start_display="10:00 AM, June 25",
                duration_minutes=30,
            )
        ]
    )
    with patch(
        "modules.ai.booking_handler.extract_slot_preference",
        AsyncMock(
            return_value=SlotPreference(
                type="specific", parsed_dt="2030-06-25T00:00:00+00:00", raw="the 25th"
            )
        ),
    ):
        result = await handler._handle_asking_time(state, user_text="the 25th")
    cal.book_meeting.assert_not_called()       # never auto-booked midnight
    assert not result.meeting_booked
    cal.get_free_slots.assert_awaited()         # offered that day's real openings
    assert "opening" in (result.speak_override or "").lower()


@pytest.mark.asyncio
async def test_confirming_reoffers_on_availability_question():
    """In CONFIRMING, 'what times are available?' re-states the slot, not a reset."""
    future = datetime(2030, 6, 25, 10, 0, tzinfo=timezone.utc).isoformat()
    state = _make_state(phase=PHASE_CONFIRMING, parsed_dt=future)
    handler, cal, _mem = _make_handler(state)
    result = await handler._handle_confirming(
        state, user_text="What date and time are available?"
    )
    cal.book_meeting.assert_not_called()
    assert state.phase == PHASE_CONFIRMING            # did not reset the flow
    assert "opening" in (result.speak_override or "").lower()
    assert "june 25" in (result.speak_override or "").lower()


@pytest.mark.asyncio
async def test_date_only_via_has_time_flag_not_midnight():
    """'Tomorrow' (UTC-midnight, 5:30 AM IST) must offer slots, not book 5:30 AM.

    Regression for call-a93db1f7-65f33e14fe: has_time=False routes to offering
    that day's real slots regardless of the timezone-shifted parsed time.
    """
    state = _make_state(phase=PHASE_ASKING_TIME, timezone="Asia/Kolkata")
    handler, cal, _mem = _make_handler(state)
    slot_start = datetime(2030, 6, 23, 4, 30, tzinfo=timezone.utc)  # 10:00 IST
    cal.get_free_slots = AsyncMock(
        return_value=[
            FreeSlot(
                start=slot_start,
                end=slot_start + timedelta(minutes=30),
                start_display="10:00 AM, June 23",
                duration_minutes=30,
            )
        ]
    )
    with patch(
        "modules.ai.booking_handler.extract_slot_preference",
        AsyncMock(
            return_value=SlotPreference(
                type="specific",
                parsed_dt="2030-06-23T00:00:00+00:00",  # 5:30 AM IST — the bug
                raw="tomorrow",
                has_time=False,
            )
        ),
    ):
        result = await handler._handle_asking_time(state, user_text="tomorrow")
    cal.book_meeting.assert_not_called()       # never booked 5:30 AM
    assert not result.meeting_booked
    cal.get_free_slots.assert_awaited()         # offered that day's real slots
    assert "opening" in (result.speak_override or "").lower()


@pytest.mark.asyncio
async def test_pick_and_confirm_looks_ahead_when_today_empty():
    """When today has no openings, offer the next available day — don't repeat
    'no openings today' (regression for the repeated-line behaviour)."""
    state = _make_state(phase=PHASE_ASKING_TIME)
    handler, cal, _mem = _make_handler(state)
    tomorrow_start = datetime(2030, 6, 24, 10, 0, tzinfo=timezone.utc)
    # First call (today) → empty; look-ahead (tomorrow) → one slot.
    cal.get_free_slots = AsyncMock(
        side_effect=[
            [],
            [
                FreeSlot(
                    start=tomorrow_start,
                    end=tomorrow_start + timedelta(minutes=30),
                    start_display="10:00 AM, June 24",
                    duration_minutes=30,
                )
            ],
        ]
    )
    result = await handler._pick_and_confirm(state)
    assert cal.get_free_slots.await_count >= 2   # looked ahead past the empty day
    assert "opening" in (result.speak_override or "").lower()
    assert "june 24" in (result.speak_override or "").lower()
    assert state.phase == PHASE_CONFIRMING

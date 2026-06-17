"""Unit tests for conversation flow, booking validation, and hallucination guards."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from modules.ai.booking_handler import (
    BookingHandler,
    _user_named_slot,
)
from modules.ai.booking_state import (
    PHASE_BOOKED,
    PHASE_IDLE,
    PHASE_SUGGESTING,
    BookingState,
)
from modules.ai.conversation_flow import (
    ConversationFlowState,
    STAGE_IDENTITY,
    STAGE_PITCH,
    agent_offered_multiple_slots,
    claims_booking_success,
    claims_email_sent,
    flow_instruction_block,
    is_direct_question,
    is_email_request,
    sanitize_hallucinated_claims,
    update_flow_from_turn,
)
from modules.ai.schema import ChatMessage, MessageRole
from modules.calendar.schema import FreeSlot


def _msg(role: MessageRole, content: str) -> ChatMessage:
    return ChatMessage(role=role, content=content)


# ---------------------------------------------------------------------------
# Issue 1 & 2 — duplicate greeting / pitch
# ---------------------------------------------------------------------------


def test_identity_not_repeated_after_confirmation():
    history = [
        _msg(MessageRole.ASSISTANT, "Hi, is this Nishant Kumar?"),
    ]
    state = ConversationFlowState()
    state = update_flow_from_turn(
        state, user_text="Hello", history=history, value_prop=""
    )
    assert state.stage_done(STAGE_IDENTITY)
    block = flow_instruction_block(state)
    assert "Do NOT ask 'Is this" in block


def test_pitch_not_repeated_after_delivery():
    history = [
        _msg(MessageRole.ASSISTANT, "Is this Nishant Kumar?"),
        _msg(MessageRole.USER, "Yes, this is Nishant."),
        _msg(
            MessageRole.ASSISTANT,
            "Great! This is Nishant from Google — we help teams with AI voice agents.",
        ),
    ]
    state = ConversationFlowState()
    state = update_flow_from_turn(
        state,
        user_text="Yes, this is Nishant Kumar.",
        history=history,
        value_prop="AI voice agents",
    )
    assert state.stage_done(STAGE_PITCH)
    block = flow_instruction_block(state)
    assert "Do NOT repeat the introduction" in block


# ---------------------------------------------------------------------------
# Issue 3 — direct questions
# ---------------------------------------------------------------------------


def test_direct_question_detection():
    assert is_direct_question("What do you provide?")
    assert is_direct_question("how does it work")
    assert not is_direct_question("Yes, this is Nishant.")


# ---------------------------------------------------------------------------
# Issue 4 — ambiguous slot confirmation
# ---------------------------------------------------------------------------


def test_agent_offered_multiple_slots():
    agent = "Would Tuesday at 10 AM or Thursday at 2 PM work for you?"
    assert agent_offered_multiple_slots(agent)


def test_ambiguous_yes_on_multiple_slots():
    slots = [
        FreeSlot(
            start=datetime(2026, 6, 17, 10, 0, tzinfo=timezone.utc),
            end=datetime(2026, 6, 17, 10, 30, tzinfo=timezone.utc),
            start_display="Tuesday at 10 AM",
            duration_minutes=30,
        ),
        FreeSlot(
            start=datetime(2026, 6, 19, 14, 0, tzinfo=timezone.utc),
            end=datetime(2026, 6, 19, 14, 30, tzinfo=timezone.utc),
            start_display="Thursday at 2 PM",
            duration_minutes=30,
        ),
    ]
    state = BookingState(
        phase=PHASE_SUGGESTING,
        suggested_slots=[s.model_dump(mode="json") for s in slots],
        call_id="c1",
        org_id=str(uuid.uuid4()),
        lead_email="lead@example.com",
    )
    assert not _user_named_slot("Yes", state)


@pytest.mark.asyncio
async def test_suggesting_phase_rejects_bare_yes():
    org_id = uuid.uuid4()
    slots = [
        FreeSlot(
            start=datetime(2026, 6, 17, 10, 0, tzinfo=timezone.utc),
            end=datetime(2026, 6, 17, 10, 30, tzinfo=timezone.utc),
            start_display="Tuesday at 10 AM",
            duration_minutes=30,
        ),
        FreeSlot(
            start=datetime(2026, 6, 19, 14, 0, tzinfo=timezone.utc),
            end=datetime(2026, 6, 19, 14, 30, tzinfo=timezone.utc),
            start_display="Thursday at 2 PM",
            duration_minutes=30,
        ),
    ]
    state = BookingState(
        phase=PHASE_SUGGESTING,
        suggested_slots=[s.model_dump(mode="json") for s in slots],
        call_id="c1",
        org_id=str(org_id),
        lead_email="lead@example.com",
    )
    mem = AsyncMock()
    mem.get = AsyncMock(return_value=state)
    mem.save = AsyncMock()
    handler = BookingHandler(
        calendar_svc=MagicMock(),
        booking_memory=mem,
        openai_client=MagicMock(),
    )
    result = await handler._handle_suggesting(state, user_text="Yes")
    assert result.consumed
    assert "Which works better" in (result.speak_override or "")


# ---------------------------------------------------------------------------
# Issue 5 & 6 — hallucination guards
# ---------------------------------------------------------------------------


def test_sanitize_false_booking_claim():
    reply = "Great! I'll schedule Tuesday at 10 AM for you."
    fixed = sanitize_hallucinated_claims(
        reply, calendar_booked=False, email_sent=False
    )
    assert "Which option" in fixed
    assert claims_booking_success(reply)


def test_sanitize_unicode_apostrophe_booking_claim():
    reply = "That works perfectly. I\u2019ll schedule our call for tomorrow at 11 AM."
    fixed = sanitize_hallucinated_claims(
        reply, calendar_booked=False, email_sent=False
    )
    assert "Which option" in fixed
    assert claims_booking_success(reply)


def test_sanitize_unicode_apostrophe_email_claim():
    reply = "I\u2019ll send a confirmation email right away."
    fixed = sanitize_hallucinated_claims(
        reply, calendar_booked=False, email_sent=False
    )
    assert "Which option" in fixed
    assert claims_booking_success(reply)


def test_claims_block_expanded_phrases():
    assert claims_booking_success("Meeting confirmed for tomorrow.")
    assert claims_booking_success("You're all set for Thursday.")
    assert claims_booking_success("I'll book that for you.")
    assert claims_email_sent("I will send confirmation email shortly.")
    assert claims_email_sent("I'll send confirmation email right away.")


def test_sanitize_allows_confirmed_booking():
    reply = "Your meeting is booked for Tuesday at 10 AM."
    assert (
        sanitize_hallucinated_claims(
            reply, calendar_booked=True, email_sent=True
        )
        == reply
    )


def test_email_request_detection():
    assert is_email_request("Can you send confirmation through email?")


@pytest.mark.asyncio
async def test_email_request_only_confirms_on_success():
    org_id = uuid.uuid4()
    state = BookingState(
        phase=PHASE_BOOKED,
        calendar_booked=True,
        email_sent_success=False,
        call_id="c1",
        org_id=str(org_id),
        lead_email="lead@example.com",
        lead_name="Nishant",
        parsed_dt="2026-06-17T10:00:00+00:00",
    )
    handler = BookingHandler(
        calendar_svc=MagicMock(),
        booking_memory=AsyncMock(),
        openai_client=MagicMock(),
    )
    with patch(
        "common.email.meeting_confirmation.send_meeting_confirmation",
        new_callable=AsyncMock,
        return_value=False,
    ):
        result = await handler._handle_email_request(state)
    assert result.consumed
    assert result.email_success is False
    assert "wasn't able to send" in (result.speak_override or "")


# ---------------------------------------------------------------------------
# Issue 7 — call complete
# ---------------------------------------------------------------------------


def test_call_complete_on_closing_ack():
    history = [
        _msg(MessageRole.ASSISTANT, "Your meeting is booked."),
    ]
    state = ConversationFlowState(call_complete_pending=True)
    state = update_flow_from_turn(
        state, user_text="Thanks, that's all", history=history
    )
    assert state.call_complete

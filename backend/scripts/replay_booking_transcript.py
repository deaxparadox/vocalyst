#!/usr/bin/env python3
"""Replay the reported booking hallucination scenario and show corrected behavior.

Run from the backend directory:
    python scripts/replay_booking_transcript.py
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from modules.ai.booking_handler import BookingHandler
from modules.ai.booking_intents import SlotPreference
from modules.ai.booking_state import BookingState
from modules.ai.conversation_flow import sanitize_hallucinated_claims
from modules.calendar.schema import BookedEvent


ORG_ID = uuid.uuid4()
CALL_ID = "transcript-replay"


def _print_turn(speaker: str, text: str) -> None:
    print(f"\n{speaker}:\n  {text}")


async def main() -> None:
    user_turn = "We can meet tomorrow at 11 AM"
    llm_raw = "That works perfectly. I\u2019ll schedule our call for tomorrow at 11 AM."
    llm_email_raw = "I\u2019ll send a confirmation email right away."

    print("=" * 60)
    print("TRANSCRIPT REPLAY — booking workflow fixes")
    print("=" * 60)

    print("\n--- BEFORE (reported bug) ---")
    _print_turn("User", user_turn)
    _print_turn("AI (LLM, unverified)", llm_raw)
    _print_turn("AI (later, unverified)", llm_email_raw)
    print("\n  Result: no calendar event, no email, false success claims spoken.")

    print("\n--- AFTER (with fixes) ---")
    _print_turn("User", user_turn)

    sanitized = sanitize_hallucinated_claims(
        llm_raw, calendar_booked=False, email_sent=False
    )
    _print_turn("AI (LLM sanitized — would NOT be spoken if booking consumes turn)", sanitized)

    state = BookingState(
        phase="idle",
        lead_email="lead@example.com",
        lead_name="Lead",
        org_id=str(ORG_ID),
        call_id=CALL_ID,
        timezone="UTC",
    )
    mem = AsyncMock()
    mem.get = AsyncMock(return_value=state)
    mem.save = AsyncMock()

    cal = MagicMock()
    cal.get_integration = MagicMock(return_value=MagicMock())
    cal.is_slot_available = AsyncMock(return_value=True)
    cal.book_meeting = AsyncMock(
        return_value=BookedEvent(
            event_id="evt-replay",
            meet_link="https://meet.google.com/replay",
            html_link="https://calendar.google.com/replay",
            start_iso="2026-06-18T11:00:00+00:00",
            end_iso="2026-06-18T11:30:00+00:00",
            start_display="11:00 AM, June 18",
            title="Meeting",
        )
    )

    handler = BookingHandler(
        calendar_svc=cal,
        booking_memory=mem,
        openai_client=MagicMock(),
    )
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
        result = await handler.process_turn(
            call_id=CALL_ID,
            user_text=user_turn,
            agent_text=llm_raw,
            org_id=ORG_ID,
            lead_id=None,
            lead_email="lead@example.com",
            lead_name="Lead",
        )

    _print_turn("AI (booking handler — verified, spoken instead of LLM)", result.speak_override or "")

    print("\n--- Orchestrator enforcement (booking before GPT) ---")
    print("  BEFORE: GPT ran first → hallucinated booking/email claims could be spoken")
    print("  AFTER:  BookingHandler runs first → GPT skipped when consumed=True")
    print(f"  GPT skipped on this turn: {result.consumed}")
    print(f"  calendar API called: {cal.book_meeting.await_count == 1}")
    print(f"  meeting_booked: {result.meeting_booked}")
    print(f"  calendar_success: {result.calendar_success}")
    print(f"  email_success: {result.email_success}")
    print(f"  consumed turn (LLM skipped): {result.consumed}")

    blocked_email = sanitize_hallucinated_claims(
        llm_email_raw, calendar_booked=False, email_sent=False
    )
    print(f"\n  Unverified email claim blocked: {blocked_email != llm_email_raw}")
    _print_turn("Blocked email hallucination becomes", blocked_email)


if __name__ == "__main__":
    asyncio.run(main())

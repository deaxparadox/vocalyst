"""Orchestrator booking-first enforcement tests."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from modules.ai.booking_handler import BookingTurnResult
from modules.ai.conversation_flow import sanitize_hallucinated_claims
from modules.ai.orchestrator import ConversationOrchestrator
from modules.ai.schema import ChatTurnStats, QualificationSnapshot
from modules.ai.service import TurnResult
from modules.ai.state import ConversationState


CALL_ID = "orch-booking-test"
ORG_ID = uuid.uuid4()


class _FakeTTSSession:
  def __init__(self) -> None:
    self.spoken: list[tuple[str, str]] = []

  async def speak(self, text: str, **kwargs) -> None:
    self.spoken.append((text, kwargs.get("source", "default")))

  async def interrupt(self):
    return MagicMock()


def _make_orchestrator(
    *,
    booking_handler: MagicMock | None,
    ai: MagicMock | None = None,
) -> tuple[ConversationOrchestrator, _FakeTTSSession, MagicMock]:
    tts_session = _FakeTTSSession()
    ai_svc = ai or MagicMock()
    ai_svc.get_last_assistant_text = AsyncMock(return_value="Would you like to schedule a call?")
    ai_svc.record_handler_turn = AsyncMock()
    ai_svc.mark_call_booking_complete = AsyncMock()
    ai_svc.respond_turn = AsyncMock()

    orch = ConversationOrchestrator(
        ai=ai_svc,
        stt_streamer=MagicMock(),
        tts_streamer=MagicMock(),
        room=CALL_ID,
        call_id=CALL_ID,
        organization_id=ORG_ID,
        booking_handler=booking_handler,
    )
    orch._state_machine._state = ConversationState.LISTENING  # noqa: SLF001
    return orch, tts_session, ai_svc


def _turn_result(reply: str) -> TurnResult:
    return TurnResult(
        reply=reply,
        stats=ChatTurnStats(latency_ms=10),
        qualification=QualificationSnapshot(
            framework="BANT",
            status="in_progress",
            score=0,
        ),
        history_length=2,
    )


async def _passthrough_retry(coro_factory, *_args, **_kwargs):
    return await coro_factory()


async def _passthrough_timeout(coro, **_kwargs):
    return await coro


@pytest.mark.asyncio
async def test_booking_handler_consumed_skips_gpt():
    handler = MagicMock()
    handler.process_turn = AsyncMock(
        return_value=BookingTurnResult(
            speak_override="Your meeting has been booked for 11:00 AM, June 18.",
            consumed=True,
            meeting_booked=True,
            calendar_success=True,
            email_success=True,
        )
    )
    orch, tts, ai = _make_orchestrator(booking_handler=handler)

    from config.settings import settings

    with (
        patch.object(settings, "LLM_BOOKING_TOOLS_ENABLED", False),
        patch.object(orch, "_safe_speak", new_callable=AsyncMock) as speak_mock,
    ):
        await orch._handle_user_turn(tts, "We can meet tomorrow at 11 AM")

    ai.respond_turn.assert_not_awaited()
    ai.record_handler_turn.assert_awaited_once()
    speak_mock.assert_awaited_once()
    assert speak_mock.await_args.kwargs.get("source") == "booking"


@pytest.mark.asyncio
async def test_booking_handler_skipped_runs_gpt():
    handler = MagicMock()
    handler.process_turn = AsyncMock(return_value=BookingTurnResult(consumed=False))
    orch, tts, ai = _make_orchestrator(booking_handler=handler)
    ai.respond_turn = AsyncMock(
        return_value=_turn_result("Thanks for sharing — what else can I help with?")
    )

    with (
        patch.object(orch, "_safe_speak", new_callable=AsyncMock) as speak_mock,
        patch("modules.ai.orchestrator.with_timeout", side_effect=_passthrough_timeout),
        patch("modules.ai.orchestrator.with_retry", side_effect=_passthrough_retry),
    ):
        await orch._handle_user_turn(tts, "What does your product do?")

    ai.respond_turn.assert_awaited_once()
    speak_mock.assert_awaited_once()
    assert speak_mock.await_args.kwargs.get("source") != "booking"


@pytest.mark.asyncio
async def test_flag_on_bypasses_phase_machine_and_runs_gpt():
    """Increment 2 (spec §3.1): with LLM_BOOKING_TOOLS_ENABLED, the rigid phase
    machine is bypassed entirely — respond_turn (the LLM, which owns the tools)
    drives every turn, even when the legacy handler WOULD have consumed it."""
    from config.settings import settings

    handler = MagicMock()
    handler.process_turn = AsyncMock(
        return_value=BookingTurnResult(
            speak_override="Your meeting has been booked.",
            consumed=True,
            meeting_booked=True,
        )
    )
    orch, tts, ai = _make_orchestrator(booking_handler=handler)
    ai.respond_turn = AsyncMock(
        return_value=_turn_result("Sure — what day works best for you?")
    )

    with (
        patch.object(settings, "LLM_BOOKING_TOOLS_ENABLED", True),
        patch.object(orch, "_safe_speak", new_callable=AsyncMock) as speak_mock,
        patch("modules.ai.orchestrator.with_timeout", side_effect=_passthrough_timeout),
        patch("modules.ai.orchestrator.with_retry", side_effect=_passthrough_retry),
    ):
        await orch._handle_user_turn(tts, "We can meet tomorrow at 11 AM")

    handler.process_turn.assert_not_awaited()
    ai.respond_turn.assert_awaited_once()
    speak_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_tool_path_booking_sets_meeting_status_booked():
    """Increment 2 bugfix #3: a booking via the tool path must update
    meeting_status, not leave the call recorded as not_booked."""
    from config.settings import settings
    from modules.ai.orchestrator import MEETING_STATUS_BOOKED

    orch, tts, ai = _make_orchestrator(booking_handler=None)
    booked = _turn_result("You're all set — your meeting is booked for 2 PM, June 23.")
    booked.meeting_booked = True
    ai.respond_turn = AsyncMock(return_value=booked)

    with (
        patch.object(settings, "LLM_BOOKING_TOOLS_ENABLED", True),
        patch.object(orch, "_safe_speak", new_callable=AsyncMock),
        patch("modules.ai.orchestrator.with_timeout", side_effect=_passthrough_timeout),
        patch("modules.ai.orchestrator.with_retry", side_effect=_passthrough_retry),
    ):
        await orch._handle_user_turn(tts, "The 2 PM works")

    assert orch._meeting_status == MEETING_STATUS_BOOKED


@pytest.mark.asyncio
async def test_booking_failure_speaks_handler_message_not_gpt():
    handler = MagicMock()
    handler.process_turn = AsyncMock(
        return_value=BookingTurnResult(
            speak_override=(
                "Currently our calendar system is unavailable. "
                "Someone from our team will contact you shortly to confirm a meeting time."
            ),
            consumed=True,
            calendar_success=False,
        )
    )
    orch, tts, ai = _make_orchestrator(booking_handler=handler)
    ai.respond_turn = AsyncMock(
        return_value=_turn_result("Great, your meeting is booked.")
    )

    with patch.object(orch, "_safe_speak", new_callable=AsyncMock) as speak_mock:
        await orch._handle_user_turn(tts, "Let's meet tomorrow at 11 AM")

    ai.respond_turn.assert_not_awaited()
    spoken_text = speak_mock.await_args.args[1]
    assert "calendar system is unavailable" in spoken_text
    assert "meeting is booked" not in spoken_text.lower()


@pytest.mark.asyncio
async def test_no_booking_handler_skipped_logs_and_runs_gpt():
    orch, tts, ai = _make_orchestrator(booking_handler=None)
    ai.respond_turn = AsyncMock(return_value=_turn_result("Happy to help."))

    with (
        patch.object(orch, "_safe_speak", new_callable=AsyncMock),
        patch("modules.ai.orchestrator.with_timeout", side_effect=_passthrough_timeout),
        patch("modules.ai.orchestrator.with_retry", side_effect=_passthrough_retry),
    ):
        await orch._handle_user_turn(tts, "Hello")

    ai.respond_turn.assert_awaited_once()


@pytest.mark.asyncio
async def test_booking_success_path_verified_confirmation():
    handler = MagicMock()
    handler.process_turn = AsyncMock(
        return_value=BookingTurnResult(
            speak_override=(
                "Your meeting has been booked for 11:00 AM, June 18. "
                "I've sent a calendar invitation with the Google Meet link to your email."
            ),
            consumed=True,
            meeting_booked=True,
            calendar_success=True,
            email_success=True,
        )
    )
    orch, tts, ai = _make_orchestrator(booking_handler=handler)

    with patch.object(orch, "_safe_speak", new_callable=AsyncMock) as speak_mock:
        await orch._handle_user_turn(tts, "Tomorrow at 11 works")

    spoken = speak_mock.await_args.args[1]
    assert "Your meeting has been booked for" in spoken
    assert "I've sent a calendar invitation" in spoken


def test_gpt_hallucination_blocked_when_not_booked():
    raw = "Great, your meeting is booked. I'll send the confirmation email shortly."
    fixed = sanitize_hallucinated_claims(
        raw, calendar_booked=False, email_sent=False
    )
    assert fixed != raw
    assert "booked" not in fixed.lower() or "which option" in fixed.lower()


def test_gpt_allowed_after_verified_booking():
    raw = "Your meeting is booked for Tuesday at 10 AM."
    assert (
        sanitize_hallucinated_claims(
            raw, calendar_booked=True, email_sent=True
        )
        == raw
    )

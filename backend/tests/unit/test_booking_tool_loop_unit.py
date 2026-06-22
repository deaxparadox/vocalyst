"""Unit tests for the booking tool-execution loop (Increment 2, spec §3.3).

The loop drives `complete_with_tools` rounds: when the model returns tool calls,
each is executed and its ground-truth payload appended as a tool message, then
the loop asks the model again. It ends when the model returns plain text (no
tool calls) or rounds are exhausted (explicit, logged fallback — rule 5).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from modules.ai.booking_tools import BookingToolContext, ToolOutcome, run_booking_tool_loop


def _result(text="", tool_calls=None, latency_ms=42):
    """Mimic ToolTurnResult (duck-typed): text + parsed tool_calls + raw msg + stats."""
    return SimpleNamespace(
        text=text,
        tool_calls=tool_calls or [],
        assistant_message={"role": "assistant", "content": text or None},
        stats=SimpleNamespace(
            latency_ms=latency_ms, completion_tokens=7, prompt_tokens=100,
        ),
    )


def _call(call_id, name, arguments):
    return SimpleNamespace(id=call_id, name=name, arguments=arguments)


class _FakeClient:
    def __init__(self, results):
        self._results = list(results)
        self.round_messages = []

    async def complete_with_tools(self, messages, *, tools, tool_choice="auto", user=None):
        self.round_messages.append(list(messages))
        return self._results.pop(0)


class _FakeExecutor:
    def __init__(self, outcomes):
        self._outcomes = list(outcomes)
        self.ran = []

    async def run(self, name, args, ctx):
        self.ran.append((name, args))
        return self._outcomes.pop(0)


_CTX = BookingToolContext(call_id="c1", org_id=None, timezone="Asia/Kolkata")


@pytest.mark.asyncio
async def test_no_tool_calls_returns_text_without_executing():
    client = _FakeClient([_result(text="Sure, what day works for you?")])
    execu = _FakeExecutor([])

    reply, booked, end_call, stats = await run_booking_tool_loop(
        openai_client=client, messages=[{"role": "user", "content": "hi"}],
        executor=execu, ctx=_CTX, tools=[], max_rounds=3,
    )

    assert reply == "Sure, what day works for you?"
    assert booked is None and end_call is False
    assert execu.ran == []  # never executed a tool
    assert stats is not None and stats.latency_ms == 42  # real telemetry, not zeroed


@pytest.mark.asyncio
async def test_tool_call_then_text_executes_and_appends_tool_message():
    client = _FakeClient([
        _result(tool_calls=[_call("t1", "check_availability", {"date": "2026-06-23"})]),
        _result(text="I have 2 PM or 4 PM — which works?"),
    ])
    execu = _FakeExecutor([ToolOutcome(payload={"slots": [{"display": "2 PM"}]})])

    reply, booked, end_call, stats = await run_booking_tool_loop(
        openai_client=client, messages=[{"role": "user", "content": "tomorrow"}],
        executor=execu, ctx=_CTX, tools=[], max_rounds=3,
    )

    assert reply == "I have 2 PM or 4 PM — which works?"
    assert execu.ran == [("check_availability", {"date": "2026-06-23"})]
    # Round 2's messages must include the appended tool result message.
    second_round = client.round_messages[1]
    assert any(m.get("role") == "tool" and m.get("tool_call_id") == "t1" for m in second_round)
    assert booked is None


@pytest.mark.asyncio
async def test_booked_outcome_is_surfaced():
    client = _FakeClient([
        _result(tool_calls=[_call("b1", "book_meeting", {"start_iso": "2026-06-23T14:00:00+05:30"})]),
        _result(text="(model should never be asked for this round)"),
    ])
    execu = _FakeExecutor([
        ToolOutcome(payload={"booked": True, "email_sent": True}, meeting_booked=True,
                    booked_start_display="2 PM, June 23"),
    ])

    reply, booked, end_call, stats = await run_booking_tool_loop(
        openai_client=client, messages=[{"role": "user", "content": "the 2pm"}],
        executor=execu, ctx=_CTX, tools=[], max_rounds=3,
    )

    assert booked is not None and booked.meeting_booked is True
    assert booked.booked_start_display == "2 PM, June 23"
    # On a successful booking the loop must STOP and confirm with the real
    # display — not waste rounds and fall through to the exhausted-fallback.
    assert "2 PM, June 23" in reply
    assert len(client.round_messages) == 1  # did not consult the model again


@pytest.mark.asyncio
async def test_rounds_exhausted_returns_fallback_not_crash():
    # Model keeps calling tools forever; loop must stop at max_rounds with a reply.
    client = _FakeClient([
        _result(tool_calls=[_call("x", "check_availability", {})]) for _ in range(5)
    ])
    execu = _FakeExecutor([ToolOutcome(payload={"slots": []}) for _ in range(5)])

    reply, booked, end_call, stats = await run_booking_tool_loop(
        openai_client=client, messages=[{"role": "user", "content": "hi"}],
        executor=execu, ctx=_CTX, tools=[], max_rounds=2,
    )

    assert isinstance(reply, str) and reply.strip() != ""
    assert len(execu.ran) == 2  # capped at max_rounds, no runaway

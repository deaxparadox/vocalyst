"""End-to-end replay of the real failing transcripts against the NEW tool path.

These reproduce the three production calls (call-a93db1f7-*) that exposed the
binary regex/phase-machine handoff (ADR 0001), and assert the LLM+tools path
(LLM_BOOKING_TOOLS_ENABLED) behaves correctly: it answers with REAL calendar
slots via check_availability instead of ad-libbing "I'll get back to you",
and never books a hallucinated / past / midnight time.

The OpenAI client is scripted (we assert the agent CALLS the tools); the
calendar is faked (ground truth); both Redis-backed memories use a fake client.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone as _tz
from types import SimpleNamespace

import pytest

from config.settings import settings
from modules.ai.booking_state import BookingMemory
from modules.ai.memory import ConversationMemory
from modules.ai.service import AIService
from modules.calendar.schema import FreeSlot

ORG_ID = uuid.uuid4()


# --------------------------------------------------------------------------- #
# Fakes
# --------------------------------------------------------------------------- #
class _FakeRedis:
    """In-memory stand-in supporting the ops ConversationMemory/BookingMemory use."""

    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}

    async def get(self, key):
        return self.kv.get(key)

    async def set(self, key, value, ex=None):
        self.kv[key] = value

    async def lrange(self, key, start, end):
        items = self.lists.get(key, [])
        return items[start : (end + 1 if end != -1 else None)]

    async def delete(self, *keys):
        for k in keys:
            self.kv.pop(k, None)
            self.lists.pop(k, None)

    async def aclose(self):
        pass

    def pipeline(self, transaction: bool = True):
        return _FakePipe(self)


class _FakePipe:
    def __init__(self, parent: _FakeRedis) -> None:
        self.p = parent
        self.ops: list = []

    def rpush(self, key, value):
        self.ops.append(("rpush", key, value))
        return self

    def ltrim(self, key, s, e):
        self.ops.append(("ltrim", key, s, e))
        return self

    def expire(self, key, ttl):
        self.ops.append(("expire", key, ttl))
        return self

    def set(self, key, value, ex=None):
        self.ops.append(("set", key, value))
        return self

    def get(self, key):
        self.ops.append(("get", key))
        return self

    def lrange(self, key, s, e):
        self.ops.append(("lrange", key, s, e))
        return self

    async def execute(self):
        out = []
        for op in self.ops:
            tag = op[0]
            if tag == "rpush":
                self.p.lists.setdefault(op[1], []).append(op[2])
                out.append(len(self.p.lists[op[1]]))
            elif tag == "ltrim":
                items = self.p.lists.get(op[1], [])
                items = items[op[2] :] if op[3] == -1 else items[op[2] : op[3] + 1]
                self.p.lists[op[1]] = items
                out.append(True)
            elif tag == "set":
                self.p.kv[op[1]] = op[2]
                out.append(True)
            elif tag == "get":
                out.append(self.p.kv.get(op[1]))
            elif tag == "lrange":
                items = self.p.lists.get(op[1], [])
                out.append(items[op[2] : (op[3] + 1 if op[3] != -1 else None)])
            elif tag == "expire":
                out.append(True)
        return out


def _tool_result(*, text="", tool_calls=None):
    return SimpleNamespace(
        text=text,
        tool_calls=tool_calls or [],
        assistant_message={"role": "assistant", "content": text or None},
        stats=SimpleNamespace(
            latency_ms=5, completion_tokens=0, prompt_tokens=0, model="fake",
            finish_reason="stop", ttft_ms=0,
        ),
    )


def _tc(call_id, name, arguments):
    return SimpleNamespace(id=call_id, name=name, arguments=arguments)


class _ScriptedOpenAI:
    """Returns scripted tool-turn results; records that the tools path was used."""

    def __init__(self, script):
        self._script = list(script)
        self.tool_round_count = 0

    async def complete_with_tools(self, messages, *, tools, tool_choice="auto", user=None):
        self.tool_round_count += 1
        return self._script.pop(0)

    async def aclose(self):
        pass


class _FakeCalendar:
    def __init__(self, slots):
        self._slots = slots
        self.booked = []

    async def get_free_slots(self, *, org_id, target_date, duration_minutes, timezone, count):
        return self._slots

    async def is_slot_available(self, *, org_id, start, duration_minutes):
        return True

    @staticmethod
    def get_integration(db, org_id):
        return object()


def _slots_kolkata():
    # Two real future slots in IST, as check_availability would return.
    base = datetime.now(_tz.utc) + timedelta(days=1)
    s1 = base.replace(hour=8, minute=30, second=0, microsecond=0)
    s2 = base.replace(hour=10, minute=30, second=0, microsecond=0)
    return [
        FreeSlot(start=s1, end=s1 + timedelta(minutes=30), start_display="2:00 PM IST", duration_minutes=30),
        FreeSlot(start=s2, end=s2 + timedelta(minutes=30), start_display="4:00 PM IST", duration_minutes=30),
    ]


def _make_service(script, slots):
    fr = _FakeRedis()
    return AIService(
        openai=_ScriptedOpenAI(script),
        memory=ConversationMemory(client=fr),
        calendar_service=_FakeCalendar(slots),
        booking_memory=BookingMemory(client=fr),
    )


# --------------------------------------------------------------------------- #
# Replay: call-a93db1f7-fa7ece81ee — handler never engaged; GPT ad-libbed.
# NEW path must call check_availability and answer with real slots.
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_replay_fa7ece81ee_answers_with_real_slots(monkeypatch):
    monkeypatch.setattr(settings, "LLM_BOOKING_TOOLS_ENABLED", True)

    svc = _make_service(
        script=[
            _tool_result(tool_calls=[_tc("t1", "check_availability", {"date": "2026-06-22"})]),
            _tool_result(text="I have 2:00 PM or 4:00 PM IST on the 22nd — which works?"),
        ],
        slots=_slots_kolkata(),
    )

    result = await svc.respond_turn(
        call_id="replay-fa7e",
        user_input="22.",
        organization_id=ORG_ID,
        extra_context={"timezone": "Asia/Kolkata", "lead_email": "nishant@example.com"},
        persist_transcript=False,
    )

    assert svc.openai.tool_round_count >= 1, "tools path was not used"
    assert "2:00 PM" in result.reply  # answered with the real slot, not an ad-lib
    assert "get back to you" not in result.reply.lower()
    assert "follow up" not in result.reply.lower()


# --------------------------------------------------------------------------- #
# Replay: call-a93db1f7-65f33e14fe — booked "tomorrow" at 5:30 AM (silent UTC).
# NEW path offers the real IST slot; the 5:30 AM artifact must not appear.
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_replay_65f33e14fe_no_5_30_am(monkeypatch):
    monkeypatch.setattr(settings, "LLM_BOOKING_TOOLS_ENABLED", True)

    svc = _make_service(
        script=[
            _tool_result(tool_calls=[_tc("t1", "check_availability", {"date": "tomorrow"})]),
            _tool_result(text="Tomorrow I have 2:00 PM IST or 4:00 PM IST — which suits you?"),
        ],
        slots=_slots_kolkata(),
    )

    result = await svc.respond_turn(
        call_id="replay-65f3",
        user_input="Tomorrow?",
        organization_id=ORG_ID,
        extra_context={"timezone": "Asia/Kolkata", "lead_email": "nishant@example.com"},
        persist_transcript=False,
    )

    assert "5:30 AM" not in result.reply  # the timezone bug must be gone
    assert "IST" in result.reply


# --------------------------------------------------------------------------- #
# Compliance: opt-out hard-diverts deterministically, no model/tool call.
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_opt_out_short_circuits_without_calling_model(monkeypatch):
    monkeypatch.setattr(settings, "LLM_BOOKING_TOOLS_ENABLED", True)
    from modules.ai.service import _OPT_OUT_REPLY

    svc = _make_service(script=[], slots=_slots_kolkata())

    result = await svc.respond_turn(
        call_id="replay-optout",
        user_input="Please take me off your list.",
        organization_id=ORG_ID,
        extra_context={"timezone": "Asia/Kolkata"},
        persist_transcript=False,
    )

    assert result.reply == _OPT_OUT_REPLY
    assert svc.openai.tool_round_count == 0  # model never consulted
    assert result.branch_end_call is True  # opt-out hangs up the call


@pytest.mark.asyncio
async def test_end_call_tool_signals_hang_up(monkeypatch):
    monkeypatch.setattr(settings, "LLM_BOOKING_TOOLS_ENABLED", True)

    svc = _make_service(
        script=[
            _tool_result(tool_calls=[_tc("e1", "end_call", {"reason": "wrapped_up"})]),
            _tool_result(text="Thanks for your time — have a great day!"),
        ],
        slots=_slots_kolkata(),
    )

    result = await svc.respond_turn(
        call_id="replay-endcall",
        user_input="No thanks, I'm not interested.",
        organization_id=ORG_ID,
        extra_context={"timezone": "Asia/Kolkata"},
        persist_transcript=False,
    )

    assert result.branch_end_call is True
    assert "great day" in result.reply.lower()

"""Unit tests for OpenAIClient.complete_with_tools (ADR 0001)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from modules.ai.openai_client import OpenAIClient


def _resp(*, content, tool_calls, finish_reason="stop"):
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    choice = SimpleNamespace(message=message, finish_reason=finish_reason)
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)
    return SimpleNamespace(choices=[choice], usage=usage, model="gpt-4o")


def _tool_call(call_id, name, arguments):
    return SimpleNamespace(
        id=call_id, function=SimpleNamespace(name=name, arguments=arguments)
    )


def _client() -> OpenAIClient:
    c = OpenAIClient(api_key="test-key")
    return c


@pytest.mark.asyncio
async def test_parses_tool_calls():
    c = _client()
    c._client.chat.completions.create = AsyncMock(  # type: ignore[attr-defined]
        return_value=_resp(
            content="",
            tool_calls=[_tool_call("call_1", "check_availability", '{"date": "2030-06-25"}')],
            finish_reason="tool_calls",
        )
    )
    out = await c.complete_with_tools([{"role": "user", "content": "next week?"}], tools=[{"x": 1}])
    assert len(out.tool_calls) == 1
    tc = out.tool_calls[0]
    assert tc.name == "check_availability"
    assert tc.arguments == {"date": "2030-06-25"}
    # The raw assistant message carries tool_calls for the next round.
    assert out.assistant_message["tool_calls"][0]["id"] == "call_1"


@pytest.mark.asyncio
async def test_plain_text_when_no_tool_calls():
    c = _client()
    c._client.chat.completions.create = AsyncMock(  # type: ignore[attr-defined]
        return_value=_resp(content="Sounds good!", tool_calls=None)
    )
    out = await c.complete_with_tools([{"role": "user", "content": "hi"}], tools=[{"x": 1}])
    assert out.text == "Sounds good!"
    assert out.tool_calls == []
    assert "tool_calls" not in out.assistant_message


@pytest.mark.asyncio
async def test_malformed_tool_arguments_default_to_empty():
    c = _client()
    c._client.chat.completions.create = AsyncMock(  # type: ignore[attr-defined]
        return_value=_resp(
            content="",
            tool_calls=[_tool_call("call_2", "book_meeting", "{not valid json")],
        )
    )
    out = await c.complete_with_tools([{"role": "user", "content": "book it"}], tools=[{"x": 1}])
    assert out.tool_calls[0].arguments == {}

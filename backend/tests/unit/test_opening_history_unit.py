"""Unit tests for opening-greeting persistence in conversation memory."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest

from modules.ai.memory import ConversationMemory
from modules.ai.schema import MessageRole
from modules.ai.service import AIService


class _FakeRedis:
    def __init__(self) -> None:
        self.strings: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        items = self.lists.get(key, [])
        return items[start : end + 1 if end != -1 else None]

    async def aclose(self) -> None:
        pass

    def pipeline(self, transaction: bool = True):
        return _FakePipeline(self)


class _FakePipeline:
    def __init__(self, parent: _FakeRedis) -> None:
        self._parent = parent
        self._ops: list = []

    def rpush(self, key, value):
        self._ops.append(("rpush", key, value))
        return self

    def ltrim(self, key, start, end):
        self._ops.append(("ltrim", key, start, end))
        return self

    def expire(self, key, ttl):
        self._ops.append(("expire", key, ttl))
        return self

    def lrange(self, key, start, end):
        self._ops.append(("lrange", key, start, end))
        return self

    def get(self, key):
        self._ops.append(("get", key))
        return self

    async def execute(self):
        results = []
        for op in self._ops:
            tag = op[0]
            if tag == "rpush":
                _, key, value = op
                self._parent.lists.setdefault(key, []).append(value)
                results.append(len(self._parent.lists[key]))
            elif tag == "ltrim":
                _, key, start, end = op
                items = self._parent.lists.get(key, [])
                if end == -1:
                    items = items[start:]
                else:
                    items = items[start : end + 1]
                self._parent.lists[key] = items
                results.append(True)
            elif tag == "expire":
                results.append(True)
            elif tag == "lrange":
                _, key, start, end = op
                items = self._parent.lists.get(key, [])
                results.append(
                    items[start : end + 1 if end != -1 else None]
                )
            elif tag == "get":
                _, key = op
                results.append(self._parent.strings.get(key))
        self._ops.clear()
        return results


@pytest.fixture
def call_id() -> str:
    return f"test-opening-{uuid.uuid4().hex[:8]}"


@pytest.fixture
def ai_service() -> AIService:
    memory = ConversationMemory(client=_FakeRedis())
    return AIService(openai=MagicMock(), memory=memory)


@pytest.mark.asyncio
async def test_record_opening_greeting_writes_assistant_history(
    ai_service: AIService, call_id: str
):
    opening = "Hi, this is Alex from Acme Corporation."
    recorded = await ai_service.record_opening_greeting(
        call_id=call_id, text=opening
    )
    assert recorded is True

    history = await ai_service.memory.get_history(call_id)
    assert len(history) == 1
    assert history[0].role == MessageRole.ASSISTANT
    assert history[0].content == opening
    assert history[0].metadata == {"source": "opening", "scripted": True}


@pytest.mark.asyncio
async def test_record_opening_greeting_is_idempotent(
    ai_service: AIService, call_id: str
):
    opening = "Hi, this is Alex from Acme Corporation."
    assert await ai_service.record_opening_greeting(
        call_id=call_id, text=opening
    )
    assert await ai_service.record_opening_greeting(
        call_id=call_id, text=opening
    ) is False

    history = await ai_service.memory.get_history(call_id)
    assert len(history) == 1


@pytest.mark.asyncio
async def test_empty_opening_is_not_recorded(
    ai_service: AIService, call_id: str
):
    assert await ai_service.record_opening_greeting(call_id=call_id, text="") is False
    assert await ai_service.memory.get_history(call_id) == []


@pytest.mark.asyncio
async def test_first_respond_turn_includes_opening_in_snapshot_history(
    ai_service: AIService, call_id: str
):
    opening = "Hi, this is Alex from Acme Corporation."
    await ai_service.record_opening_greeting(call_id=call_id, text=opening)

    snapshot = await ai_service.memory.snapshot(call_id)
    assert len(snapshot.history) == 1
    assert snapshot.history[0].content == opening
    assert snapshot.history[0].role == MessageRole.ASSISTANT

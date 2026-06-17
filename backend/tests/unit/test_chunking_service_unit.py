"""Unit tests for :mod:`modules.knowledge.chunking_service`."""

from __future__ import annotations

import pytest

from modules.knowledge.chunking_service import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    ChunkingService,
)


pytestmark = pytest.mark.unit

SERVICE = ChunkingService()


def _build_text(service: ChunkingService, unit: str, target_tokens: int) -> str:
    parts: list[str] = []
    while service.count_tokens("\n\n".join(parts)) < target_tokens:
        parts.append(unit)
    return "\n\n".join(parts)


def test_defaults_use_expected_token_window():
    service = ChunkingService()
    assert service.chunk_size == DEFAULT_CHUNK_SIZE == 800
    assert service.overlap == DEFAULT_CHUNK_OVERLAP == 150


def test_invalid_overlap_raises():
    with pytest.raises(ValueError, match="smaller than chunk_size"):
        ChunkingService(chunk_size=100, overlap=100)


def test_empty_text_returns_empty_list():
    assert SERVICE.chunk_text("") == []
    assert SERVICE.chunk_text("   \n\n  ") == []


def test_short_text_returns_single_chunk():
    text = "A short knowledge-base paragraph about pricing."
    chunks = SERVICE.chunk_text(text)
    assert chunks == [text]


def test_each_chunk_respects_token_limit():
    paragraph = (
        "This is a sentence about our platform capabilities and customer outcomes. "
        "Another sentence adds more detail about integrations and security posture."
    )
    text = _build_text(SERVICE, paragraph, target_tokens=2500)
    chunks = SERVICE.chunk_text(text)

    assert len(chunks) > 1
    for chunk in chunks:
        assert SERVICE.count_tokens(chunk) <= DEFAULT_CHUNK_SIZE


def test_consecutive_chunks_overlap():
    paragraph = (
        "We help revenue teams automate outbound calling with AI voice agents. "
        "Each call is grounded in company knowledge and qualification playbooks."
    )
    text = _build_text(SERVICE, paragraph, target_tokens=2200)
    chunks = SERVICE.chunk_text(text)

    assert len(chunks) >= 2
    tail = chunks[0][-120:]
    assert any(token in chunks[1] for token in tail.split() if len(token) > 4)


def test_preserves_paragraph_boundaries_when_possible():
    service = ChunkingService(chunk_size=120, overlap=20)
    para_one = "Alpha paragraph about onboarding and setup for new customers."
    para_two = "Beta paragraph about analytics dashboards and reporting exports."
    text = f"{para_one}\n\n{para_two}"

    chunks = service.chunk_text(text)

    assert len(chunks) == 1
    assert "Alpha paragraph" in chunks[0]
    assert "Beta paragraph" in chunks[0]
    assert para_one in chunks[0]
    assert para_two in chunks[0]


def test_splits_on_paragraph_boundary_before_token_limit():
    service = ChunkingService(chunk_size=40, overlap=8)
    para_one = (
        "First paragraph with enough words to consume most of the chunk budget here "
        "and should not share a chunk with the following paragraph."
    )
    para_two = (
        "Second paragraph should begin in the next chunk instead of being cut mid sentence "
        "because the chunker prefers paragraph boundaries."
    )
    text = f"{para_one}\n\n{para_two}"

    assert service.count_tokens(para_one) <= 40
    assert service.count_tokens(text) > 40

    chunks = service.chunk_text(text)

    assert len(chunks) >= 2
    assert para_one in chunks[0]
    assert "Second paragraph" in chunks[1]


def test_hard_splits_oversized_sentence():
    service = ChunkingService(chunk_size=40, overlap=8)
    long_sentence = "word " * 200
    chunks = service.chunk_text(long_sentence)

    assert len(chunks) > 1
    for chunk in chunks:
        assert service.count_tokens(chunk) <= 40


def test_normalize_collapses_excess_whitespace():
    text = "Title line\n\n\n\nBody line   with   spaces"
    chunks = SERVICE.chunk_text(text)
    assert chunks == ["Title line\n\nBody line with spaces"]

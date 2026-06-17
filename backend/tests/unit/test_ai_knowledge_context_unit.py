"""Unit tests for company knowledge injection in agent turns."""

from __future__ import annotations

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from modules.ai.knowledge_context import (
    augment_user_input_for_llm,
    organization_id_from_meta,
)
from modules.knowledge.schema import RetrievalChunk, RetrievalContext

pytestmark = pytest.mark.unit


def test_organization_id_from_meta_parses_uuid_string():
    org_id = uuid.uuid4()
    assert organization_id_from_meta({"organization_id": str(org_id)}) == org_id


def test_organization_id_from_meta_returns_none_for_missing_or_invalid():
    assert organization_id_from_meta({}) is None
    assert organization_id_from_meta({"organization_id": "not-a-uuid"}) is None


def test_augment_user_input_returns_original_when_org_missing():
    result = asyncio.run(augment_user_input_for_llm(None, "What is pricing?"))
    assert result == "What is pricing?"


def test_augment_user_input_returns_original_when_not_configured():
    retrieval = MagicMock()
    retrieval.is_configured.return_value = False

    result = asyncio.run(
        augment_user_input_for_llm(
            uuid.uuid4(),
            "What is pricing?",
            retrieval=retrieval,
        )
    )

    assert result == "What is pricing?"
    retrieval.retrieve.assert_not_called()


def test_augment_user_input_returns_original_when_retrieval_empty():
    org_id = uuid.uuid4()
    retrieval = MagicMock()
    retrieval.is_configured.return_value = True
    retrieval.retrieve = AsyncMock(
        return_value=RetrievalContext(
            organization_id=org_id,
            query="refund policy",
            chunks=[],
            context="",
        )
    )

    result = asyncio.run(
        augment_user_input_for_llm(
            org_id,
            "refund policy",
            retrieval=retrieval,
        )
    )

    assert result == "refund policy"


def test_augment_user_input_prepends_company_knowledge():
    org_id = uuid.uuid4()
    retrieval = MagicMock()
    retrieval.is_configured.return_value = True
    retrieval.retrieve = AsyncMock(
        return_value=RetrievalContext(
            organization_id=org_id,
            query="refund policy",
            chunks=[
                RetrievalChunk(
                    vector_id="vec-1",
                    score=0.9,
                    text="Refunds are available within 30 days.",
                )
            ],
            context="[1] Refunds are available within 30 days.",
        )
    )

    result = asyncio.run(
        augment_user_input_for_llm(
            org_id,
            "What is your refund policy?",
            retrieval=retrieval,
        )
    )

    assert "Relevant company knowledge (prioritize this when answering):" in result
    assert "[1] Refunds are available within 30 days." in result
    assert result.endswith("User message:\nWhat is your refund policy?")
    retrieval.retrieve.assert_awaited_once_with(
        org_id, "What is your refund policy?"
    )


def test_augment_user_input_falls_back_on_retrieval_error():
    org_id = uuid.uuid4()
    retrieval = MagicMock()
    retrieval.is_configured.return_value = True
    retrieval.retrieve = AsyncMock(side_effect=RuntimeError("pinecone down"))

    result = asyncio.run(
        augment_user_input_for_llm(
            org_id,
            "hello",
            retrieval=retrieval,
        )
    )

    assert result == "hello"

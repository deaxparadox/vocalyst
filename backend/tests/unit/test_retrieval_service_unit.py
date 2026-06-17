"""Unit tests for :mod:`modules.knowledge.retrieval_service`."""

from __future__ import annotations

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from modules.knowledge.exceptions import EmbeddingValidationError, PineconeConfigError
from modules.knowledge.retrieval_service import RetrievalService
from modules.knowledge.schema import VectorQueryMatch

pytestmark = pytest.mark.unit


def _service(
    *,
    embed_vector: list[float] | None = None,
    matches: list[VectorQueryMatch] | None = None,
) -> RetrievalService:
    embedding = MagicMock()
    embedding.embed_text = AsyncMock(
        return_value=embed_vector or [0.1, 0.2, 0.3]
    )

    pinecone = MagicMock()
    pinecone.is_configured.return_value = True
    pinecone.query_vectors = AsyncMock(return_value=matches or [])

    return RetrievalService(embedding=embedding, pinecone=pinecone, top_k=10)


def test_retrieve_embeds_queries_pinecone_and_formats_context():
    org_id = uuid.uuid4()
    source_id = uuid.uuid4()
    document_id = uuid.uuid4()
    matches = [
        VectorQueryMatch(
            id="vec-1",
            score=0.91,
            metadata={
                "text": "Our refund policy allows returns within 30 days.",
                "knowledge_source_id": str(source_id),
                "document_id": str(document_id),
                "chunk_index": 0,
            },
        ),
        VectorQueryMatch(
            id="vec-2",
            score=0.82,
            metadata={
                "text": "Support hours are 9am to 5pm ET.",
                "knowledge_source_id": str(source_id),
                "document_id": str(document_id),
                "chunk_index": 1,
            },
        ),
    ]
    service = _service(matches=matches)

    with patch.object(
        RetrievalService, "_load_source_ids", return_value={source_id}
    ):
        result = asyncio.run(
            service.retrieve(org_id, "What is your refund policy?")
        )

    service._embedding.embed_text.assert_awaited_once_with(
        "What is your refund policy?"
    )
    service._pinecone.query_vectors.assert_awaited_once_with(
        org_id,
        [0.1, 0.2, 0.3],
        top_k=10,
    )
    assert result.organization_id == org_id
    assert result.query == "What is your refund policy?"
    assert len(result.chunks) == 2
    assert result.chunks[0].text.startswith("Our refund policy")
    assert result.chunks[0].knowledge_source_id == source_id
    assert result.chunks[0].document_id == document_id
    assert result.chunks[0].chunk_index == 0
    assert "[1] Our refund policy allows returns within 30 days." in result.context
    assert "[2] Support hours are 9am to 5pm ET." in result.context


def test_retrieve_rejects_empty_user_message():
    service = _service()

    with pytest.raises(EmbeddingValidationError, match="user_message"):
        asyncio.run(service.retrieve(uuid.uuid4(), "   "))


def test_retrieve_requires_pinecone_configuration():
    embedding = MagicMock()
    embedding.embed_text = AsyncMock(return_value=[0.1, 0.2])

    pinecone = MagicMock()
    pinecone.is_configured.return_value = False

    service = RetrievalService(embedding=embedding, pinecone=pinecone)

    with pytest.raises(PineconeConfigError, match="not configured"):
        asyncio.run(service.retrieve(uuid.uuid4(), "hello"))


def test_retrieve_returns_empty_context_when_no_matches():
    service = _service(matches=[])

    with patch.object(RetrievalService, "_load_source_ids", return_value=set()):
        result = asyncio.run(service.retrieve(uuid.uuid4(), "pricing details"))

    assert result.chunks == []
    assert result.context == ""


def test_retrieve_skips_matches_without_text():
    source_id = uuid.uuid4()
    service = _service(
        matches=[
            VectorQueryMatch(id="vec-empty", score=0.5, metadata={}),
            VectorQueryMatch(
                id="vec-ok",
                score=0.4,
                metadata={
                    "text": "Valid chunk",
                    "knowledge_source_id": str(source_id),
                },
            ),
        ]
    )

    with patch.object(
        RetrievalService, "_load_source_ids", return_value={source_id}
    ):
        result = asyncio.run(service.retrieve(uuid.uuid4(), "help"))

    assert len(result.chunks) == 1
    assert result.chunks[0].text == "Valid chunk"
    assert result.context == "[1] Valid chunk"


def test_retrieve_filters_chunks_from_deleted_sources():
    org_id = uuid.uuid4()
    active_id = uuid.uuid4()
    deleted_id = uuid.uuid4()
    service = _service(
        matches=[
            VectorQueryMatch(
                id="vec-deleted",
                score=0.95,
                metadata={
                    "text": "Stale content",
                    "knowledge_source_id": str(deleted_id),
                },
            ),
            VectorQueryMatch(
                id="vec-active",
                score=0.80,
                metadata={
                    "text": "Current content",
                    "knowledge_source_id": str(active_id),
                },
            ),
        ]
    )

    with patch.object(
        RetrievalService, "_load_source_ids", return_value={active_id}
    ):
        result = asyncio.run(service.retrieve(org_id, "pricing"))

    assert len(result.chunks) == 1
    assert result.chunks[0].text == "Current content"


def test_is_configured_requires_embedding_and_pinecone():
    with (
        patch(
            "modules.knowledge.retrieval_service.EmbeddingService.is_configured",
            return_value=True,
        ),
        patch(
            "modules.knowledge.retrieval_service.PineconeService.is_configured",
            return_value=False,
        ),
    ):
        assert RetrievalService.is_configured() is False

    with (
        patch(
            "modules.knowledge.retrieval_service.EmbeddingService.is_configured",
            return_value=True,
        ),
        patch(
            "modules.knowledge.retrieval_service.PineconeService.is_configured",
            return_value=True,
        ),
    ):
        assert RetrievalService.is_configured() is True

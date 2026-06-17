"""Unit tests for :mod:`modules.knowledge.embedding_service`."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from openai import RateLimitError

from modules.ai.exceptions import AIConfigError, AIRateLimitError
from modules.knowledge.embedding_service import (
    DEFAULT_EMBEDDING_MODEL,
    EmbeddingService,
)
from modules.knowledge.exceptions import EmbeddingValidationError


pytestmark = pytest.mark.unit


def _embedding_response(texts: list[str], *, total_tokens: int = 10) -> SimpleNamespace:
    return SimpleNamespace(
        data=[
            SimpleNamespace(index=i, embedding=[float(i), float(i + 1), 0.5])
            for i in range(len(texts))
        ],
        usage=SimpleNamespace(total_tokens=total_tokens),
        model=DEFAULT_EMBEDDING_MODEL,
    )


def _service_with_client(client: MagicMock) -> EmbeddingService:
    return EmbeddingService(client=client, batch_size=2, max_retries=2)


def test_default_model_is_text_embedding_3_small():
    service = EmbeddingService(client=MagicMock())
    assert service.model == DEFAULT_EMBEDDING_MODEL == "text-embedding-3-small"


def test_is_configured_reflects_openai_api_key():
    with patch("modules.knowledge.embedding_service.settings") as settings:
        settings.OPENAI_API_KEY = ""
        assert EmbeddingService.is_configured() is False
        settings.OPENAI_API_KEY = "sk-test"
        assert EmbeddingService.is_configured() is True


def test_build_client_requires_api_key():
    with (
        patch("modules.knowledge.embedding_service.settings") as settings,
        pytest.raises(AIConfigError, match="OPENAI_API_KEY"),
    ):
        settings.OPENAI_API_KEY = ""
        EmbeddingService()


def test_embed_text_returns_single_vector():
    client = MagicMock()
    client.embeddings.create = AsyncMock(
        return_value=_embedding_response(["hello world"])
    )
    service = _service_with_client(client)

    vector = asyncio.run(service.embed_text("hello world"))

    assert vector == [0.0, 1.0, 0.5]
    client.embeddings.create.assert_awaited_once_with(
        model=DEFAULT_EMBEDDING_MODEL,
        input=["hello world"],
    )


def test_embed_texts_batches_requests_and_preserves_order():
    client = MagicMock()
    client.embeddings.create = AsyncMock(
        side_effect=[
            _embedding_response(["one", "two"], total_tokens=4),
            _embedding_response(["three"], total_tokens=2),
        ]
    )
    service = _service_with_client(client)

    vectors = asyncio.run(service.embed_texts(["one", "two", "three"]))

    assert vectors == [
        [0.0, 1.0, 0.5],
        [1.0, 2.0, 0.5],
        [0.0, 1.0, 0.5],
    ]
    assert client.embeddings.create.await_count == 2


def test_embed_texts_empty_input_returns_empty_list():
    service = _service_with_client(MagicMock())
    assert asyncio.run(service.embed_texts([])) == []


def test_empty_text_raises_validation_error():
    service = _service_with_client(MagicMock())
    with pytest.raises(EmbeddingValidationError, match="must not be empty"):
        asyncio.run(service.embed_text("   "))


def test_retries_transient_rate_limit_errors():
    client = MagicMock()
    rate_limit = RateLimitError(
        "rate limited",
        response=MagicMock(status_code=429),
        body=None,
    )
    client.embeddings.create = AsyncMock(
        side_effect=[
            rate_limit,
            _embedding_response(["retry me"]),
        ]
    )
    service = _service_with_client(client)

    with patch(
        "modules.knowledge.embedding_service.with_retry",
        wraps=__import__(
            "modules.ai.recovery", fromlist=["with_retry"]
        ).with_retry,
    ):
        vector = asyncio.run(service.embed_text("retry me"))

    assert vector == [0.0, 1.0, 0.5]
    assert client.embeddings.create.await_count == 2


def test_rate_limit_exhausts_retries():
    client = MagicMock()
    rate_limit = RateLimitError(
        "rate limited",
        response=MagicMock(status_code=429),
        body=None,
    )
    client.embeddings.create = AsyncMock(side_effect=rate_limit)
    service = EmbeddingService(client=client, batch_size=2, max_retries=1)

    with pytest.raises(AIRateLimitError):
        asyncio.run(service.embed_text("still failing"))

    assert client.embeddings.create.await_count == 2

"""OpenAI embedding generation for the Company Knowledge Base.

Uses ``text-embedding-3-small`` by default. Supports single-text and
batched embedding calls with bounded retries on transient provider errors.
"""

from __future__ import annotations

import time
from typing import Sequence

from openai import AsyncOpenAI

from common.logging import get_logger
from config.settings import settings
from modules.ai.exceptions import (
    AIConfigError,
    AIProviderError,
    AIRateLimitError,
    AITimeoutError,
)
from modules.ai.openai_client import OpenAIClient
from modules.ai.recovery import RetryPolicy, with_retry
from modules.knowledge.exceptions import EmbeddingValidationError

log = get_logger("knowledge.embedding")

DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"

_RETRY_POLICY = RetryPolicy(
    max_attempts=3,
    base_backoff_seconds=0.5,
    max_backoff_seconds=4.0,
    retry_on=(AIRateLimitError, AITimeoutError, AIProviderError),
)


class EmbeddingService:
    """Generate vector embeddings via the OpenAI embeddings API."""

    def __init__(
        self,
        *,
        client: AsyncOpenAI | None = None,
        model: str | None = None,
        batch_size: int | None = None,
        max_retries: int | None = None,
    ) -> None:
        self._model = model or settings.OPENAI_EMBEDDING_MODEL
        self._batch_size = batch_size or settings.OPENAI_EMBEDDING_BATCH_SIZE
        self._max_retries = (
            max_retries
            if max_retries is not None
            else settings.OPENAI_EMBEDDING_MAX_RETRIES
        )
        self._client = client or self._build_client()
        self._owns_client = client is None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @staticmethod
    def is_configured() -> bool:
        return bool((settings.OPENAI_API_KEY or "").strip())

    @property
    def model(self) -> str:
        return self._model

    async def embed_text(self, text: str) -> list[float]:
        """Embed a single text string."""

        cleaned = self._validate_text(text)
        embeddings = await self.embed_texts([cleaned])
        return embeddings[0]

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed multiple texts, batching requests to the provider."""

        if not texts:
            return []

        cleaned = [self._validate_text(text) for text in texts]
        results: list[list[float]] = []
        total_tokens = 0

        for start in range(0, len(cleaned), self._batch_size):
            batch = cleaned[start : start + self._batch_size]
            batch_vectors, batch_tokens = await self._embed_batch(batch)
            results.extend(batch_vectors)
            total_tokens += batch_tokens

        log.info(
            "knowledge.embedding.batch_complete",
            model=self._model,
            input_count=len(cleaned),
            batch_size=self._batch_size,
            total_tokens=total_tokens,
        )
        return results

    async def aclose(self) -> None:
        if self._owns_client:
            try:
                await self._client.close()
            except Exception:  # pragma: no cover - defensive
                log.exception("knowledge.embedding.close_failed")

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _build_client(self) -> AsyncOpenAI:
        if not self.is_configured():
            raise AIConfigError("OPENAI_API_KEY is not set")

        return AsyncOpenAI(
            api_key=settings.OPENAI_API_KEY,
            base_url=settings.OPENAI_BASE_URL or None,
            organization=settings.OPENAI_ORG_ID or None,
            timeout=settings.OPENAI_TIMEOUT_SECONDS,
            max_retries=0,
        )

    async def _embed_batch(
        self,
        texts: list[str],
    ) -> tuple[list[list[float]], int]:
        t0 = time.perf_counter()

        async def _attempt() -> tuple[list[list[float]], int]:
            try:
                response = await self._client.embeddings.create(
                    model=self._model,
                    input=texts,
                )
            except Exception as exc:
                OpenAIClient._raise_translated(exc, self._model)
                raise  # pragma: no cover

            ordered = sorted(response.data, key=lambda item: item.index)
            vectors = [list(item.embedding) for item in ordered]
            usage = getattr(response, "usage", None)
            total_tokens = int(getattr(usage, "total_tokens", 0) or 0)
            return vectors, total_tokens

        policy = RetryPolicy(
            max_attempts=self._max_retries + 1,
            base_backoff_seconds=_RETRY_POLICY.base_backoff_seconds,
            max_backoff_seconds=_RETRY_POLICY.max_backoff_seconds,
            jitter=_RETRY_POLICY.jitter,
            retry_on=_RETRY_POLICY.retry_on,
            on_retry=self._log_retry,
        )
        vectors, total_tokens = await with_retry(
            _attempt,
            policy,
            label="knowledge.embedding.create",
        )

        latency_ms = int((time.perf_counter() - t0) * 1000)
        log.info(
            "knowledge.embedding.batch_done",
            model=self._model,
            input_count=len(texts),
            total_tokens=total_tokens,
            latency_ms=latency_ms,
        )
        return vectors, total_tokens

    @staticmethod
    def _validate_text(text: str) -> str:
        cleaned = (text or "").strip()
        if not cleaned:
            raise EmbeddingValidationError("text must not be empty")
        return cleaned

    @staticmethod
    def _log_retry(attempt: int, exc: BaseException) -> None:
        log.warning(
            "knowledge.embedding.retry",
            attempt=attempt,
            error_type=type(exc).__name__,
            error=str(exc),
        )

"""Semantic retrieval over the org-scoped knowledge vector index."""

from __future__ import annotations

import asyncio
import uuid

from common.logging import get_logger
from config.settings import settings
from modules.knowledge.embedding_service import EmbeddingService
from modules.knowledge.exceptions import EmbeddingValidationError, PineconeConfigError
from modules.knowledge.pinecone_service import (
    META_CHUNK_INDEX,
    META_DOCUMENT_ID,
    META_KNOWLEDGE_SOURCE_ID,
    META_TEXT,
    PineconeService,
)
from modules.knowledge.repository import KnowledgeSourceRepository
from modules.knowledge.schema import RetrievalChunk, RetrievalContext, RetrievalMetrics, VectorQueryMatch

log = get_logger("knowledge.retrieval")


def _count_context_tokens(text: str) -> int:
    import tiktoken
    return len(tiktoken.get_encoding("cl100k_base").encode(text))


class RetrievalService:
    """Embed a user query and retrieve relevant knowledge chunks."""

    def __init__(
        self,
        *,
        embedding: EmbeddingService | None = None,
        pinecone: PineconeService | None = None,
        top_k: int | None = None,
        score_threshold: float | None = None,
    ) -> None:
        self._embedding = embedding or EmbeddingService()
        self._pinecone = pinecone or PineconeService()
        self._top_k = top_k if top_k is not None else settings.KNOWLEDGE_RETRIEVAL_TOP_K
        self._score_threshold = (
            score_threshold if score_threshold is not None
            else settings.KNOWLEDGE_MIN_SIMILARITY_SCORE
        )

    @staticmethod
    def is_configured() -> bool:
        return EmbeddingService.is_configured() and PineconeService.is_configured()

    async def retrieve(
        self,
        organization_id: uuid.UUID,
        user_message: str,
        *,
        top_k: int | None = None,
    ) -> RetrievalContext:
        """Return the top matching knowledge chunks for ``user_message``."""

        query = (user_message or "").strip()
        if not query:
            raise EmbeddingValidationError("user_message must not be empty")

        if not self._pinecone.is_configured():
            raise PineconeConfigError(
                "Knowledge retrieval is not configured (check Pinecone settings)"
            )

        k = top_k if top_k is not None else self._top_k
        threshold = self._score_threshold

        log.info(
            "knowledge.retrieval.start",
            organization_id=str(organization_id),
            top_k=k,
            score_threshold=threshold,
            query_length=len(query),
        )

        query_vector = await self._embedding.embed_text(query)
        matches = await self._pinecone.query_vectors(
            organization_id,
            query_vector,
            top_k=k,
        )

        active_source_ids = await asyncio.to_thread(
            self._load_source_ids, organization_id
        )

        # Active-source filter: drop chunks from deleted/inactive sources.
        active_matches = [
            match for match in matches
            if self._match_is_active(match, active_source_ids)
        ]

        # Similarity score filter: drop chunks below the quality threshold.
        above_threshold = [
            match for match in active_matches
            if match.score >= threshold
        ]
        score_filtered_count = len(active_matches) - len(above_threshold)

        # Build chunks and drop any that have no text payload.
        chunks = [
            self._match_to_chunk(match)
            for match in above_threshold
        ]
        chunks = [chunk for chunk in chunks if chunk.text.strip()]

        context = self._build_context(chunks)

        metrics = RetrievalMetrics(
            top_score=max((c.score for c in chunks), default=None),
            min_score=min((c.score for c in chunks), default=None),
            avg_score=(
                sum(c.score for c in chunks) / len(chunks) if chunks else None
            ),
            returned_chunks=len(chunks),
            filtered_chunks=score_filtered_count,
            context_tokens=_count_context_tokens(context) if context else 0,
        )

        log.info(
            "knowledge.retrieval.complete",
            organization_id=str(organization_id),
            chunk_count=len(chunks),
            context_length=len(context),
            top_score=metrics.top_score,
            min_score=metrics.min_score,
            avg_score=(
                round(metrics.avg_score, 4) if metrics.avg_score is not None else None
            ),
            returned_chunks=metrics.returned_chunks,
            score_filtered=metrics.filtered_chunks,
            context_tokens=metrics.context_tokens,
            score_threshold=threshold,
        )

        return RetrievalContext(
            organization_id=organization_id,
            query=query,
            chunks=chunks,
            context=context,
            metrics=metrics,
        )

    @staticmethod
    def _load_source_ids(organization_id: uuid.UUID) -> set[uuid.UUID]:
        from database.session import SessionLocal

        db = SessionLocal()
        try:
            return KnowledgeSourceRepository.source_ids_for_org(
                db, organization_id
            )
        finally:
            db.close()

    @staticmethod
    def _match_is_active(
        match: VectorQueryMatch,
        active_source_ids: set[uuid.UUID],
    ) -> bool:
        metadata = match.metadata or {}
        source_id = _parse_uuid(metadata.get(META_KNOWLEDGE_SOURCE_ID))
        if source_id is None:
            return False
        return source_id in active_source_ids

    @staticmethod
    def _match_to_chunk(match: VectorQueryMatch) -> RetrievalChunk:
        metadata = match.metadata or {}
        text = str(metadata.get(META_TEXT) or "").strip()

        return RetrievalChunk(
            vector_id=match.id,
            score=match.score,
            text=text,
            knowledge_source_id=_parse_uuid(metadata.get(META_KNOWLEDGE_SOURCE_ID)),
            document_id=_parse_uuid(metadata.get(META_DOCUMENT_ID)),
            chunk_index=_parse_int(metadata.get(META_CHUNK_INDEX)),
        )

    @staticmethod
    def _build_context(chunks: list[RetrievalChunk]) -> str:
        if not chunks:
            return ""

        parts: list[str] = []
        for index, chunk in enumerate(chunks, start=1):
            parts.append(f"[{index}] {chunk.text}")
        return "\n\n".join(parts)


def _parse_uuid(value: object) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _parse_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None

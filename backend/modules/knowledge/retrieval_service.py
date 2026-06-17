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
from modules.knowledge.schema import RetrievalChunk, RetrievalContext, VectorQueryMatch

log = get_logger("knowledge.retrieval")


class RetrievalService:
    """Embed a user query and retrieve relevant knowledge chunks."""

    def __init__(
        self,
        *,
        embedding: EmbeddingService | None = None,
        pinecone: PineconeService | None = None,
        top_k: int | None = None,
    ) -> None:
        self._embedding = embedding or EmbeddingService()
        self._pinecone = pinecone or PineconeService()
        self._top_k = top_k if top_k is not None else settings.KNOWLEDGE_RETRIEVAL_TOP_K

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

        log.info(
            "knowledge.retrieval.start",
            organization_id=str(organization_id),
            top_k=k,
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
        chunks = [
            self._match_to_chunk(match)
            for match in matches
            if self._match_is_active(match, active_source_ids)
        ]
        chunks = [chunk for chunk in chunks if chunk.text.strip()]
        context = self._build_context(chunks)

        log.info(
            "knowledge.retrieval.complete",
            organization_id=str(organization_id),
            chunk_count=len(chunks),
            context_length=len(context),
        )

        return RetrievalContext(
            organization_id=organization_id,
            query=query,
            chunks=chunks,
            context=context,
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

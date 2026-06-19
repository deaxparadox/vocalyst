"""Index knowledge documents: chunk → embed → Pinecone."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from common.logging import get_logger
from modules.knowledge.chunking_service import ChunkingService
from modules.knowledge.embedding_service import EmbeddingService
from modules.knowledge.exceptions import EmbeddingValidationError, ParserParseError
from modules.knowledge.model import (
    DOCUMENT_STATUS_FAILED,
    DOCUMENT_STATUS_PROCESSING,
    DOCUMENT_STATUS_READY,
    KnowledgeDocument,
)
from modules.knowledge.parser_service import ParserService
from modules.knowledge.pinecone_service import PineconeService
from modules.knowledge.repository import KnowledgeDocumentRepository
from modules.knowledge.schema import DocumentIndexResult, VectorRecord

log = get_logger("knowledge.processor")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class KnowledgeProcessorService:
    """Chunk, embed, and upsert knowledge documents into Pinecone."""

    def __init__(
        self,
        *,
        chunker: ChunkingService | None = None,
        embedder: EmbeddingService | None = None,
        pinecone: PineconeService | None = None,
        parser: ParserService | None = None,
        s3_client: Any | None = None,
    ) -> None:
        self._chunker = chunker or ChunkingService()
        self._embedder = embedder or EmbeddingService()
        self._pinecone = pinecone or PineconeService()
        self._parser = parser or ParserService()
        self._s3 = s3_client

    async def index_document(
        self,
        db: Session,
        *,
        organization_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> DocumentIndexResult:
        document = KnowledgeDocumentRepository.get(
            db,
            document_id,
            organization_id=organization_id,
        )
        if document is None:
            raise ValueError(f"Document {document_id} not found for tenant")

        KnowledgeDocumentRepository.set_status(
            db,
            document,
            DOCUMENT_STATUS_PROCESSING,
            error_message=None,
        )

        try:
            extra = document.extra_data or {}
            if extra.get("content_unchanged"):
                updated_extra = {k: v for k, v in extra.items() if k != "content_unchanged"}
                document.extra_data = updated_extra
                KnowledgeDocumentRepository.set_status(
                    db,
                    document,
                    DOCUMENT_STATUS_READY,
                    error_message=None,
                    processed_at=_utcnow(),
                )
                log.info(
                    "knowledge.processor.skipped_unchanged",
                    document_id=str(document.id),
                    page_url=document.source_url,
                    content_hash=document.content_hash,
                    action_taken="skipped",
                )
                return DocumentIndexResult(
                    document_id=document.id,
                    chunk_count=0,
                    vector_count=0,
                    skipped=True,
                )

            text = await self._resolve_document_text(document)
            log.debug(
                "knowledge.processor.chunking_start",
                document_id=str(document.id),
                text_length=len(text),
            )
            _t0 = time.perf_counter()
            chunks = await asyncio.to_thread(self._chunker.chunk_text, text)
            log.info(
                "knowledge.processor.chunking_complete",
                document_id=str(document.id),
                chunk_count=len(chunks),
                chunking_duration_ms=int((time.perf_counter() - _t0) * 1000),
            )
            if not chunks:
                raise EmbeddingValidationError("document produced no chunks")

            embeddings = await self._embedder.embed_texts(chunks)
            if self._pinecone_enabled():
                # Only delete existing vectors on re-index (skip for brand-new documents)
                if document.processed_at is not None:
                    await self._pinecone.delete_by_document(
                        organization_id,
                        document.knowledge_source_id,
                        document.id,
                    )
                vectors = [
                    VectorRecord(
                        id=f"{document.id}:{index}",
                        values=embedding,
                        organization_id=organization_id,
                        knowledge_source_id=document.knowledge_source_id,
                        document_id=document.id,
                        chunk_index=index,
                        text=chunk,
                    )
                    for index, (chunk, embedding) in enumerate(
                        zip(chunks, embeddings, strict=True)
                    )
                ]
                await self._pinecone.upsert_vectors(organization_id, vectors)
            else:
                log.warning(
                    "knowledge.processor.pinecone_skipped",
                    document_id=str(document.id),
                    reason="not_configured",
                )

            extra = dict(document.extra_data or {})
            extra["chunk_count"] = len(chunks)
            document.extra_data = extra
            KnowledgeDocumentRepository.set_status(
                db,
                document,
                DOCUMENT_STATUS_READY,
                error_message=None,
                processed_at=_utcnow(),
            )
            log.info(
                "knowledge.processor.indexed",
                document_id=str(document.id),
                page_url=document.source_url,
                content_hash=document.content_hash,
                chunk_count=len(chunks),
                action_taken="reindexed",
            )
            return DocumentIndexResult(
                document_id=document.id,
                chunk_count=len(chunks),
                vector_count=len(embeddings),
            )
        except Exception as exc:
            KnowledgeDocumentRepository.set_status(
                db,
                document,
                DOCUMENT_STATUS_FAILED,
                error_message=str(exc)[:2000],
            )
            log.exception(
                "knowledge.processor.index_failed",
                document_id=str(document.id),
            )
            raise

    def _pinecone_enabled(self) -> bool:
        checker = getattr(self._pinecone, "is_configured", None)
        if callable(checker):
            return bool(checker())
        return PineconeService.is_configured()

    async def _resolve_document_text(self, document: KnowledgeDocument) -> str:
        extra = document.extra_data or {}
        text = (extra.get("text") or "").strip()
        if text:
            return text

        markdown = (extra.get("markdown") or "").strip()
        if markdown:
            return markdown

        if document.storage_key:
            return await self._parse_uploaded_file(document)

        raise ParserParseError("document has no extractable text content")

    async def _parse_uploaded_file(self, document: KnowledgeDocument) -> str:
        if not document.storage_key:
            raise ParserParseError("document has no storage_key")

        from modules.knowledge.storage import read_knowledge_file

        data, _content_type = await read_knowledge_file(document.storage_key)
        filename = document.filename or document.title
        return await asyncio.to_thread(
            self._parser.extract_text,
            data,
            filename=filename,
            mime_type=document.mime_type,
        )

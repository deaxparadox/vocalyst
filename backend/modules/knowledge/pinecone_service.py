"""Pinecone vector store integration for the Company Knowledge Base.

Each organization maps to a dedicated Pinecone **namespace** so vector
data is partitioned without mixing tenants. Vector metadata always carries
``organization_id`` and ``knowledge_source_id`` for defence-in-depth and
for deleting all vectors belonging to a source.

This module is intentionally standalone — no HTTP routes and no agent
integration in Phase 2.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from common.logging import get_logger
from config.settings import settings
from modules.knowledge.exceptions import PineconeAPIError, PineconeConfigError
from modules.knowledge.schema import VectorQueryMatch, VectorRecord, VectorUpsertResult

log = get_logger("knowledge.pinecone")

# Metadata keys stored on every vector.
META_ORGANIZATION_ID = "organization_id"
META_KNOWLEDGE_SOURCE_ID = "knowledge_source_id"
META_DOCUMENT_ID = "document_id"
META_CHUNK_INDEX = "chunk_index"
META_TEXT = "text"

# Pinecone upsert batch size (API limit is typically 100–1000 vectors).
_UPSERT_BATCH_SIZE = 100


class PineconeService:
    """Org-namespaced wrapper around the Pinecone Python SDK."""

    def __init__(self) -> None:
        self._client: Any | None = None
        self._index: Any | None = None

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @staticmethod
    def is_configured() -> bool:
        """True when API key and an index target (host or name) are set."""

        if not settings.PINECONE_ENABLED:
            return False
        if not (settings.PINECONE_API_KEY or "").strip():
            return False
        return bool(
            (settings.PINECONE_INDEX_HOST or "").strip()
            or (settings.PINECONE_INDEX_NAME or "").strip()
        )

    @staticmethod
    def namespace_for_org(organization_id: uuid.UUID) -> str:
        """Return the Pinecone namespace for an organization."""

        prefix = (settings.PINECONE_NAMESPACE_PREFIX or "").strip()
        org_part = str(organization_id)
        return f"{prefix}{org_part}" if prefix else org_part

    def _require_index(self) -> Any:
        if not self.is_configured():
            raise PineconeConfigError()

        if self._index is not None:
            return self._index

        try:
            from pinecone import Pinecone
        except ImportError as exc:
            raise PineconeConfigError(
                "pinecone package is not installed"
            ) from exc

        try:
            self._client = Pinecone(api_key=settings.PINECONE_API_KEY.strip())
            host = (settings.PINECONE_INDEX_HOST or "").strip()
            name = (settings.PINECONE_INDEX_NAME or "").strip()
            if host:
                self._index = self._client.Index(host=host)
            elif name:
                self._index = self._client.Index(name=name)
            else:
                raise PineconeConfigError(
                    "PINECONE_INDEX_HOST or PINECONE_INDEX_NAME is required"
                )
        except PineconeConfigError:
            raise
        except Exception as exc:
            log.exception("knowledge.pinecone.init_failed")
            raise PineconeAPIError(str(exc)) from exc

        log.info(
            "knowledge.pinecone.initialized",
            index_host=host or None,
            index_name=name or None,
        )
        return self._index

    # ------------------------------------------------------------------
    # Metadata helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_metadata(record: VectorRecord) -> dict[str, Any]:
        meta: dict[str, Any] = {
            META_ORGANIZATION_ID: str(record.organization_id),
            META_KNOWLEDGE_SOURCE_ID: str(record.knowledge_source_id),
            META_DOCUMENT_ID: str(record.document_id),
            META_CHUNK_INDEX: record.chunk_index,
            META_TEXT: record.text,
        }
        if record.metadata:
            meta.update(record.metadata)
        return meta

    # ------------------------------------------------------------------
    # Upsert
    # ------------------------------------------------------------------

    async def upsert_vectors(
        self,
        organization_id: uuid.UUID,
        vectors: list[VectorRecord],
    ) -> VectorUpsertResult:
        """Upsert embedding vectors into the org namespace.

        Every record is validated to belong to ``organization_id`` before
        write. Returns the total number of vectors upserted.
        """

        if not vectors:
            namespace = self.namespace_for_org(organization_id)
            log.debug(
                "knowledge.pinecone.upsert_skipped",
                organization_id=str(organization_id),
                reason="empty_batch",
            )
            return VectorUpsertResult(upserted_count=0, namespace=namespace)

        for record in vectors:
            if record.organization_id != organization_id:
                raise PineconeAPIError(
                    "vector organization_id does not match upsert tenant"
                )

        index = self._require_index()
        namespace = self.namespace_for_org(organization_id)

        def _upsert_batch(batch: list[VectorRecord]) -> int:
            payload = [
                {
                    "id": record.id,
                    "values": record.values,
                    "metadata": self._build_metadata(record),
                }
                for record in batch
            ]
            response = index.upsert(vectors=payload, namespace=namespace)
            # SDK returns UpsertResponse with upserted_count when available.
            count = getattr(response, "upserted_count", None)
            return int(count) if count is not None else len(batch)

        total = 0
        try:
            for start in range(0, len(vectors), _UPSERT_BATCH_SIZE):
                batch = vectors[start : start + _UPSERT_BATCH_SIZE]
                total += await asyncio.to_thread(_upsert_batch, batch)
        except PineconeConfigError:
            raise
        except Exception as exc:
            log.exception(
                "knowledge.pinecone.upsert_failed",
                organization_id=str(organization_id),
                namespace=namespace,
                vector_count=len(vectors),
            )
            raise PineconeAPIError(str(exc)) from exc

        log.info(
            "knowledge.pinecone.upserted",
            organization_id=str(organization_id),
            namespace=namespace,
            upserted_count=total,
        )
        return VectorUpsertResult(upserted_count=total, namespace=namespace)

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

    async def query_vectors(
        self,
        organization_id: uuid.UUID,
        vector: list[float],
        *,
        top_k: int | None = None,
        filter_metadata: dict[str, Any] | None = None,
        include_metadata: bool = True,
        include_values: bool = False,
    ) -> list[VectorQueryMatch]:
        """Query the org namespace for nearest neighbours."""

        index = self._require_index()
        namespace = self.namespace_for_org(organization_id)
        k = top_k if top_k is not None else settings.PINECONE_DEFAULT_TOP_K

        # Always scope queries to the requesting org inside the namespace.
        org_filter: dict[str, Any] = {
            META_ORGANIZATION_ID: {"$eq": str(organization_id)}
        }
        pinecone_filter = (
            {"$and": [org_filter, filter_metadata]}
            if filter_metadata
            else org_filter
        )

        def _query() -> list[VectorQueryMatch]:
            response = index.query(
                vector=vector,
                top_k=k,
                namespace=namespace,
                include_metadata=include_metadata,
                include_values=include_values,
                filter=pinecone_filter,
            )
            matches: list[VectorQueryMatch] = []
            for match in getattr(response, "matches", []) or []:
                matches.append(
                    VectorQueryMatch(
                        id=str(match.id),
                        score=float(match.score or 0.0),
                        metadata=dict(match.metadata or {}),
                    )
                )
            return matches

        try:
            results = await asyncio.to_thread(_query)
        except PineconeConfigError:
            raise
        except Exception as exc:
            log.exception(
                "knowledge.pinecone.query_failed",
                organization_id=str(organization_id),
                namespace=namespace,
                top_k=k,
            )
            raise PineconeAPIError(str(exc)) from exc

        log.info(
            "knowledge.pinecone.queried",
            organization_id=str(organization_id),
            namespace=namespace,
            top_k=k,
            match_count=len(results),
        )
        return results

    # ------------------------------------------------------------------
    # Delete
    # ------------------------------------------------------------------

    async def delete_by_source(
        self,
        organization_id: uuid.UUID,
        knowledge_source_id: uuid.UUID,
    ) -> None:
        """Delete all vectors for a knowledge source within the org namespace."""

        index = self._require_index()
        namespace = self.namespace_for_org(organization_id)
        source_id = str(knowledge_source_id)

        # Belt-and-suspenders: filter on both org and source even though
        # the namespace already partitions by org.
        delete_filter = {
            "$and": [
                {META_ORGANIZATION_ID: {"$eq": str(organization_id)}},
                {META_KNOWLEDGE_SOURCE_ID: {"$eq": source_id}},
            ]
        }

        def _delete() -> None:
            index.delete(filter=delete_filter, namespace=namespace)

        try:
            await asyncio.to_thread(_delete)
        except PineconeConfigError:
            raise
        except Exception as exc:
            log.exception(
                "knowledge.pinecone.delete_by_source_failed",
                organization_id=str(organization_id),
                knowledge_source_id=source_id,
                namespace=namespace,
            )
            raise PineconeAPIError(str(exc)) from exc

        log.info(
            "knowledge.pinecone.deleted_by_source",
            organization_id=str(organization_id),
            knowledge_source_id=source_id,
            namespace=namespace,
        )

    async def delete_by_document(
        self,
        organization_id: uuid.UUID,
        knowledge_source_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> None:
        """Delete all vectors for a single document (re-index support)."""

        index = self._require_index()
        namespace = self.namespace_for_org(organization_id)
        delete_filter = {
            "$and": [
                {META_ORGANIZATION_ID: {"$eq": str(organization_id)}},
                {META_KNOWLEDGE_SOURCE_ID: {"$eq": str(knowledge_source_id)}},
                {META_DOCUMENT_ID: {"$eq": str(document_id)}},
            ]
        }

        def _delete() -> None:
            index.delete(filter=delete_filter, namespace=namespace)

        try:
            await asyncio.to_thread(_delete)
        except PineconeConfigError:
            raise
        except Exception as exc:
            log.exception(
                "knowledge.pinecone.delete_by_document_failed",
                organization_id=str(organization_id),
                knowledge_source_id=str(knowledge_source_id),
                document_id=str(document_id),
                namespace=namespace,
            )
            raise PineconeAPIError(str(exc)) from exc

        log.info(
            "knowledge.pinecone.deleted_by_document",
            organization_id=str(organization_id),
            knowledge_source_id=str(knowledge_source_id),
            document_id=str(document_id),
            namespace=namespace,
        )

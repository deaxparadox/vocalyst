"""FastAPI dependencies for the knowledge module."""

from __future__ import annotations

from functools import lru_cache

from modules.knowledge.crawler_service import CrawlerService
from modules.knowledge.embedding_service import EmbeddingService
from modules.knowledge.pinecone_service import PineconeService
from modules.knowledge.retrieval_service import RetrievalService


@lru_cache(maxsize=1)
def get_pinecone_service() -> PineconeService:
    """Return a process-wide :class:`PineconeService` singleton."""

    return PineconeService()


@lru_cache(maxsize=1)
def get_crawler_service() -> CrawlerService:
    """Return a process-wide :class:`CrawlerService` singleton."""

    return CrawlerService()


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """Return a process-wide :class:`EmbeddingService` singleton."""

    return EmbeddingService()


@lru_cache(maxsize=1)
def get_retrieval_service() -> RetrievalService:
    """Return a process-wide :class:`RetrievalService` singleton."""

    return RetrievalService()

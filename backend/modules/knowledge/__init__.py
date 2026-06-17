"""Company Knowledge Base — org-scoped sources and documents.

Phase 1 provides persistence only (models, migration, repositories).
Phase 2 adds :class:`PineconeService` for org-namespaced vector storage.
Phase 3 adds :class:`ParserService` for PDF/DOCX/PPTX text extraction.
Phase 4 adds :class:`CrawlerService` for Firecrawl website ingestion.
Phase 5 adds :class:`ChunkingService` for token-aware text chunking.
Phase 6 adds :class:`EmbeddingService` for OpenAI embeddings.
Phase 7 adds background ingestion jobs via Celery.
"""

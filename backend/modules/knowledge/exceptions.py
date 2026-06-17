"""Exceptions for the Company Knowledge Base module."""

from __future__ import annotations


class KnowledgeError(Exception):
    """Base error for knowledge-base operations."""

    def __init__(self, message: str, *, status_code: int = 500) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class PineconeConfigError(KnowledgeError):
    """Pinecone is not configured or required settings are missing."""

    def __init__(self, detail: str | None = None) -> None:
        msg = detail or "Pinecone is not configured (check PINECONE_API_KEY and index settings)"
        super().__init__(msg, status_code=500)


class PineconeAPIError(KnowledgeError):
    """Pinecone returned an error or the request failed."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Pinecone API error: {detail}", status_code=502)


class ParserError(KnowledgeError):
    """Base error for document parsing operations."""


class ParserUnsupportedFormatError(ParserError):
    """The document format is not supported by :class:`ParserService`."""

    def __init__(self, detail: str | None = None) -> None:
        msg = detail or "Unsupported document format (supported: PDF, DOCX, PPTX)"
        super().__init__(msg, status_code=400)


class ParserParseError(ParserError):
    """The document could not be parsed (corrupt or unreadable)."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Failed to parse document: {detail}", status_code=422)


class CrawlerError(KnowledgeError):
    """Base error for website crawling operations."""


class CrawlerConfigError(CrawlerError):
    """Firecrawl is not configured or required settings are missing."""

    def __init__(self, detail: str | None = None) -> None:
        msg = detail or "Firecrawl is not configured (check FIRECRAWL_API_KEY)"
        super().__init__(msg, status_code=500)


class CrawlerAPIError(CrawlerError):
    """Firecrawl returned an error or the crawl request failed."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Firecrawl API error: {detail}", status_code=502)


class CrawlerValidationError(CrawlerError):
    """The crawl request failed validation (e.g. invalid URL)."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail, status_code=400)


class EmbeddingError(KnowledgeError):
    """Base error for embedding generation operations."""


class EmbeddingValidationError(EmbeddingError):
    """Embedding input failed validation."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail, status_code=400)


class KnowledgeNotFoundError(KnowledgeError):
    """Knowledge source not found for the current tenant."""

    def __init__(self, detail: str | None = None) -> None:
        msg = detail or "Knowledge source not found"
        super().__init__(msg, status_code=404)


class KnowledgeConflictError(KnowledgeError):
    """Invalid state transition or duplicate resource."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail, status_code=409)


class KnowledgeValidationError(KnowledgeError):
    """Request failed validation."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail, status_code=400)


class KnowledgeConfigError(KnowledgeError):
    """Required integration is not configured."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail, status_code=503)


class KnowledgeStorageError(KnowledgeError):
    """File storage upload, download, or delete failed."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail, status_code=503)

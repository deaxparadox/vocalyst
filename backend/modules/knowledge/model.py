"""Persistence models for the Company Knowledge Base module.

Two tables:

* ``knowledge_sources`` — org-scoped containers that group related
  documents (e.g. "Product Docs", "Pricing PDFs"). ``source_type``
  describes how documents are ingested into the source.
* ``documents`` — individual knowledge items belonging to a source.
  ``status`` tracks the async processing lifecycle
  (``pending`` → ``processing`` → ``ready`` / ``failed``).

Tenant scoping
--------------
``organization_id`` is present on both tables. The service layer will
filter by tenant before touching anything; repositories accept an
``organization_id`` on every read path for defence-in-depth.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import BaseModel

# ---------------------------------------------------------------------------
# Knowledge source lifecycle
# ---------------------------------------------------------------------------

KNOWLEDGE_SOURCE_STATUS_ACTIVE = "active"
KNOWLEDGE_SOURCE_STATUS_ARCHIVED = "archived"
KNOWLEDGE_SOURCE_STATUS_PROCESSING = "processing"
KNOWLEDGE_SOURCE_STATUS_COMPLETED = "completed"
KNOWLEDGE_SOURCE_STATUS_FAILED = "failed"

ALL_KNOWLEDGE_SOURCE_STATUSES = frozenset(
    {
        KNOWLEDGE_SOURCE_STATUS_ACTIVE,
        KNOWLEDGE_SOURCE_STATUS_ARCHIVED,
        KNOWLEDGE_SOURCE_STATUS_PROCESSING,
        KNOWLEDGE_SOURCE_STATUS_COMPLETED,
        KNOWLEDGE_SOURCE_STATUS_FAILED,
    }
)

# How documents are ingested into a source.
KNOWLEDGE_SOURCE_TYPE_UPLOAD = "upload"
KNOWLEDGE_SOURCE_TYPE_URL = "url"
KNOWLEDGE_SOURCE_TYPE_MANUAL = "manual"

ALL_KNOWLEDGE_SOURCE_TYPES = frozenset(
    {
        KNOWLEDGE_SOURCE_TYPE_UPLOAD,
        KNOWLEDGE_SOURCE_TYPE_URL,
        KNOWLEDGE_SOURCE_TYPE_MANUAL,
    }
)

# ---------------------------------------------------------------------------
# Document processing lifecycle
# ---------------------------------------------------------------------------

DOCUMENT_STATUS_PENDING = "pending"
DOCUMENT_STATUS_PROCESSING = "processing"
DOCUMENT_STATUS_READY = "ready"
DOCUMENT_STATUS_FAILED = "failed"

ALL_DOCUMENT_STATUSES = frozenset(
    {
        DOCUMENT_STATUS_PENDING,
        DOCUMENT_STATUS_PROCESSING,
        DOCUMENT_STATUS_READY,
        DOCUMENT_STATUS_FAILED,
    }
)

DOCUMENT_SOURCE_TYPE_UPLOAD = "upload"
DOCUMENT_SOURCE_TYPE_URL = "url"

ALL_DOCUMENT_SOURCE_TYPES = frozenset(
    {
        DOCUMENT_SOURCE_TYPE_UPLOAD,
        DOCUMENT_SOURCE_TYPE_URL,
    }
)


class KnowledgeSource(BaseModel):
    """Org-scoped container grouping related knowledge documents."""

    __tablename__ = "knowledge_sources"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)

    source_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=KNOWLEDGE_SOURCE_TYPE_UPLOAD,
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=KNOWLEDGE_SOURCE_STATUS_ACTIVE,
        index=True,
    )

    # Source-level configuration (crawl roots, sync settings, etc.).
    extra_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    documents: Mapped[list["KnowledgeDocument"]] = relationship(
        "KnowledgeDocument",
        back_populates="knowledge_source",
        cascade="all, delete-orphan",
        order_by="KnowledgeDocument.created_at.desc()",
    )

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "name",
            name="uq_knowledge_sources_org_name",
        ),
    )


class KnowledgeDocument(BaseModel):
    """A single knowledge item stored under a :class:`KnowledgeSource`."""

    __tablename__ = "documents"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    knowledge_source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("knowledge_sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
    )

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)

    source_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=DOCUMENT_SOURCE_TYPE_UPLOAD,
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=DOCUMENT_STATUS_PENDING,
        index=True,
    )

    # Object key in blob storage (e.g. S3) when the document is file-backed.
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    extra_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    knowledge_source: Mapped["KnowledgeSource"] = relationship(
        "KnowledgeSource",
        back_populates="documents",
    )


# Composite indexes for common list queries ordered by recency.
Index(
    "ix_knowledge_sources_org_updated",
    KnowledgeSource.organization_id,
    KnowledgeSource.updated_at,
)
Index(
    "ix_documents_org_updated",
    KnowledgeDocument.organization_id,
    KnowledgeDocument.updated_at,
)
Index(
    "ix_documents_source_status",
    KnowledgeDocument.knowledge_source_id,
    KnowledgeDocument.status,
)

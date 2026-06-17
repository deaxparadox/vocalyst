"""Unit tests for KnowledgeAPIService."""

from __future__ import annotations

import asyncio
import sys
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

_mock_storage = MagicMock()
_mock_storage.validate_knowledge_filename = lambda filename: filename
_mock_storage.upload_knowledge_file = AsyncMock(
    return_value="knowledge/org/doc.pdf"
)
sys.modules.setdefault("modules.knowledge.storage", _mock_storage)

_mock_tasks = MagicMock()
sys.modules.setdefault("modules.knowledge.tasks", _mock_tasks)

from modules.knowledge.api_schema import CreateWebsiteSourceInput
from modules.knowledge.exceptions import (
    KnowledgeConflictError,
    KnowledgeNotFoundError,
    KnowledgeValidationError,
)
from modules.knowledge.model import (
    KNOWLEDGE_SOURCE_STATUS_COMPLETED,
    KNOWLEDGE_SOURCE_STATUS_PROCESSING,
    KNOWLEDGE_SOURCE_TYPE_URL,
    KnowledgeSource,
)
from modules.knowledge.service import KnowledgeAPIService

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _reset_mocks():
    _mock_tasks.reset_mock()
    _mock_storage.upload_knowledge_file.reset_mock()


def _source(**overrides) -> KnowledgeSource:
    now = datetime.now(timezone.utc)
    defaults = dict(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        name="example.com",
        source_type=KNOWLEDGE_SOURCE_TYPE_URL,
        status=KNOWLEDGE_SOURCE_STATUS_COMPLETED,
        extra_data={"root_url": "https://example.com"},
        created_by=None,
        description=None,
        created_at=now,
        updated_at=now,
    )
    defaults.update(overrides)
    return KnowledgeSource(**defaults)


def _persist_source(_db, source: KnowledgeSource) -> KnowledgeSource:
    now = datetime.now(timezone.utc)
    if source.id is None:
        source.id = uuid.uuid4()
    source.created_at = now
    source.updated_at = now
    return source


def test_delete_source_not_found():
    db = MagicMock()
    org_id = uuid.uuid4()
    with patch(
        "modules.knowledge.service.KnowledgeSourceRepository.get",
        return_value=None,
    ):
        with pytest.raises(KnowledgeNotFoundError):
            asyncio.run(
                KnowledgeAPIService.delete_source(db, org_id, uuid.uuid4())
            )


def test_delete_source_while_processing():
    db = MagicMock()
    org_id = uuid.uuid4()
    source = _source(
        organization_id=org_id,
        status=KNOWLEDGE_SOURCE_STATUS_PROCESSING,
    )
    with (
        patch(
            "modules.knowledge.service.KnowledgeSourceRepository.get",
            return_value=source,
        ),
        patch(
            "modules.knowledge.service.KnowledgeAPIService._delete_vectors_best_effort",
            new_callable=AsyncMock,
        ),
        patch(
            "modules.knowledge.service.KnowledgeAPIService._delete_storage_best_effort",
            new_callable=AsyncMock,
        ),
        patch("modules.knowledge.service.KnowledgeSourceRepository.delete"),
    ):
        asyncio.run(KnowledgeAPIService.delete_source(db, org_id, source.id))


@patch(
    "modules.knowledge.service.KnowledgeDocumentRepository.count_for_source",
    return_value=0,
)
@patch(
    "modules.knowledge.service.KnowledgeSourceRepository.create",
    side_effect=_persist_source,
)
@patch(
    "modules.knowledge.service.KnowledgeSourceRepository.get_by_name",
    return_value=None,
)
@patch(
    "modules.knowledge.service.CrawlerService._normalize_url",
    return_value="https://example.com/",
)
@patch(
    "modules.knowledge.service.CrawlerService.is_configured",
    return_value=True,
)
def test_create_website_duplicate_name(
    _configured,
    _normalize,
    _get_by_name,
    _create,
    _count,
):
    db = MagicMock()
    org_id = uuid.uuid4()
    _mock_tasks.process_website.delay.return_value = MagicMock(id="task-1")
    payload = CreateWebsiteSourceInput(
        website_url="https://example.com",
        name="Shared Name",
    )

    with patch(
        "modules.knowledge.service.KnowledgeSourceRepository.get_by_name",
        side_effect=[None, _source(name="Shared Name", organization_id=org_id)],
    ):
        KnowledgeAPIService.create_website_source(db, org_id, None, payload)
        with pytest.raises(KnowledgeConflictError):
            KnowledgeAPIService.create_website_source(
                db, org_id, None, payload
            )


@patch(
    "modules.knowledge.service.KnowledgeDocumentRepository.count_for_source",
    return_value=0,
)
@patch(
    "modules.knowledge.service.KnowledgeSourceRepository.create",
    side_effect=_persist_source,
)
@patch(
    "modules.knowledge.service.KnowledgeSourceRepository.get_by_name",
    return_value=None,
)
def test_create_file_source_persists_metadata(_get_by_name, _create, _count):
    db = MagicMock()
    org_id = uuid.uuid4()
    _mock_tasks.process_document.delay.return_value = MagicMock(id="task-2")

    result = asyncio.run(
        KnowledgeAPIService.create_file_source(
            db,
            org_id,
            None,
            file_bytes=b"%PDF-1.4",
            filename="guide.pdf",
            content_type="application/pdf",
            name="Guide",
            description="Docs",
            title="Product Guide",
        )
    )

    assert result.source.name == "Guide"
    assert result.source.extra_data["filename"] == "guide.pdf"
    _mock_storage.upload_knowledge_file.assert_awaited_once()
    _mock_tasks.process_document.delay.assert_called_once()


def test_reprocess_requires_root_url():
    db = MagicMock()
    org_id = uuid.uuid4()
    source = _source(
        organization_id=org_id,
        status=KNOWLEDGE_SOURCE_STATUS_COMPLETED,
        extra_data={},
    )
    with patch(
        "modules.knowledge.service.KnowledgeSourceRepository.get",
        return_value=source,
    ):
        with pytest.raises(KnowledgeValidationError):
            asyncio.run(
                KnowledgeAPIService.reprocess_source(db, org_id, source.id)
            )

    _mock_tasks.process_website.delay.assert_not_called()

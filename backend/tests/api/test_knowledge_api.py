"""HTTP coverage for /api/v1/knowledge (sources, websites, files)."""

from __future__ import annotations

import io
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

pytestmark = pytest.mark.api


def test_list_sources_empty(client, auth_headers):
    response = client.get("/api/v1/knowledge/sources", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"sources": []}


def test_create_website_invalid_url(client, auth_headers):
    with patch(
        "modules.knowledge.service.CrawlerService.is_configured",
        return_value=True,
    ):
        response = client.post(
            "/api/v1/knowledge/websites",
            json={"website_url": "not-a-valid-url"},
            headers=auth_headers,
        )
    assert response.status_code == 400, response.text


def test_create_website_rejects_private_url(client, auth_headers):
    with patch(
        "modules.knowledge.service.CrawlerService.is_configured",
        return_value=True,
    ):
        response = client.post(
            "/api/v1/knowledge/websites",
            json={"website_url": "http://127.0.0.1/internal"},
            headers=auth_headers,
        )
    assert response.status_code == 400, response.text


def test_create_website_not_configured(client, auth_headers):
    with patch(
        "modules.knowledge.service.CrawlerService.is_configured",
        return_value=False,
    ):
        response = client.post(
            "/api/v1/knowledge/websites",
            json={"website_url": "https://example.com"},
            headers=auth_headers,
        )
    assert response.status_code == 503, response.text


@patch("modules.knowledge.tasks.process_website", create=True)
@patch(
    "modules.knowledge.service.CrawlerService._default_source_name",
    return_value="example.com",
)
@patch(
    "modules.knowledge.service.CrawlerService._normalize_url",
    return_value="https://example.com/",
)
@patch(
    "modules.knowledge.service.CrawlerService.is_configured",
    return_value=True,
)
def test_create_website_success(
    _configured,
    _normalize,
    _default_name,
    mock_process_website,
    client,
    auth_headers,
):
    mock_process_website.delay.return_value = MagicMock(id="celery-task-1")

    response = client.post(
        "/api/v1/knowledge/websites",
        json={
            "website_url": "https://example.com",
            "description": "Marketing site",
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["task_id"] == "celery-task-1"
    assert body["source"]["source_type"] == "url"
    assert body["source"]["status"] == "processing"
    assert body["source"]["extra_data"]["root_url"] == "https://example.com/"
    mock_process_website.delay.assert_called_once()


@patch("modules.knowledge.tasks.process_document", create=True)
@patch(
    "modules.knowledge.service.upload_knowledge_file",
    new_callable=AsyncMock,
    return_value="knowledge/org/source/doc.pdf",
)
def test_create_file_success(
    mock_upload,
    mock_process_document,
    client,
    auth_headers,
):
    mock_process_document.delay.return_value = MagicMock(id="celery-task-2")

    response = client.post(
        "/api/v1/knowledge/files",
        headers=auth_headers,
        data={"name": "Product FAQ", "description": "PDF upload"},
        files={
            "file": (
                "faq.pdf",
                io.BytesIO(b"%PDF-1.4 minimal"),
                "application/pdf",
            )
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["task_id"] == "celery-task-2"
    assert body["source"]["source_type"] == "upload"
    assert body["source"]["name"] == "Product FAQ"
    mock_upload.assert_awaited_once()
    mock_process_document.delay.assert_called_once()


def test_create_file_rejects_unsupported_type(client, auth_headers):
    response = client.post(
        "/api/v1/knowledge/files",
        headers=auth_headers,
        files={
            "file": (
                "notes.txt",
                io.BytesIO(b"plain text"),
                "text/plain",
            )
        },
    )
    assert response.status_code == 400, response.text


@patch("modules.knowledge.tasks.process_website", create=True)
@patch(
    "modules.knowledge.service.CrawlerService._default_source_name",
    return_value="example.com",
)
@patch(
    "modules.knowledge.service.CrawlerService._normalize_url",
    return_value="https://example.com/",
)
@patch(
    "modules.knowledge.service.CrawlerService.is_configured",
    return_value=True,
)
def test_delete_source(
    _configured,
    _normalize,
    _default_name,
    mock_process_website,
    client,
    auth_headers,
):
    mock_process_website.delay.return_value = MagicMock(id="task-delete")

    created = client.post(
        "/api/v1/knowledge/websites",
        json={"website_url": "https://example.com"},
        headers=auth_headers,
    )
    source_id = created.json()["source"]["id"]

    from database.session import SessionLocal
    from modules.knowledge.model import KNOWLEDGE_SOURCE_STATUS_COMPLETED
    from modules.knowledge.repository import KnowledgeSourceRepository

    db = SessionLocal()
    try:
        source = KnowledgeSourceRepository.get(
            db,
            uuid.UUID(source_id),
            organization_id=uuid.UUID(
                created.json()["source"]["organization_id"]
            ),
        )
        assert source is not None
        KnowledgeSourceRepository.set_status(
            db, source, KNOWLEDGE_SOURCE_STATUS_COMPLETED
        )
        db.commit()
    finally:
        db.close()

    deleted = client.delete(
        f"/api/v1/knowledge/{source_id}",
        headers=auth_headers,
    )
    assert deleted.status_code == 204, deleted.text

    missing = client.delete(
        f"/api/v1/knowledge/{source_id}",
        headers=auth_headers,
    )
    assert missing.status_code == 404


def test_delete_source_cross_tenant_isolation(
    client, auth_headers, second_user
):
    from database.session import SessionLocal
    from modules.knowledge.model import (
        KNOWLEDGE_SOURCE_TYPE_URL,
        KnowledgeSource,
    )
    from modules.knowledge.repository import KnowledgeSourceRepository

    org_id = uuid.UUID(
        client.get("/api/v1/auth/me", headers=auth_headers).json()["organization"]["id"]
    )
    db = SessionLocal()
    try:
        source = KnowledgeSource(
            organization_id=org_id,
            name=f"Tenant Source {uuid.uuid4().hex[:6]}",
            source_type=KNOWLEDGE_SOURCE_TYPE_URL,
            status="completed",
            extra_data={"root_url": "https://example.com"},
        )
        KnowledgeSourceRepository.create(db, source)
        db.commit()
        source_id = source.id
    finally:
        db.close()

    response = client.delete(
        f"/api/v1/knowledge/{source_id}",
        headers=second_user["headers"],
    )
    assert response.status_code == 404


@patch("modules.knowledge.tasks.process_website", create=True)
@patch(
    "modules.knowledge.service.CrawlerService._default_source_name",
    return_value="example.com",
)
@patch(
    "modules.knowledge.service.CrawlerService._normalize_url",
    return_value="https://example.com/",
)
@patch(
    "modules.knowledge.service.CrawlerService.is_configured",
    return_value=True,
)
def test_reprocess_source(
    _configured,
    _normalize,
    _default_name,
    mock_process_website,
    client,
    auth_headers,
):
    mock_process_website.delay.return_value = MagicMock(id="reprocess-task")

    created = client.post(
        "/api/v1/knowledge/websites",
        json={"website_url": "https://example.com"},
        headers=auth_headers,
    )
    source_id = created.json()["source"]["id"]

    from database.session import SessionLocal
    from modules.knowledge.model import KNOWLEDGE_SOURCE_STATUS_COMPLETED
    from modules.knowledge.repository import KnowledgeSourceRepository

    db = SessionLocal()
    try:
        source = KnowledgeSourceRepository.get(
            db,
            uuid.UUID(source_id),
            organization_id=uuid.UUID(
                created.json()["source"]["organization_id"]
            ),
        )
        assert source is not None
        KnowledgeSourceRepository.set_status(
            db, source, KNOWLEDGE_SOURCE_STATUS_COMPLETED
        )
        db.commit()
    finally:
        db.close()

    response = client.post(
        f"/api/v1/knowledge/{source_id}/reprocess",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["source"]["status"] == "processing"
    assert mock_process_website.delay.call_count == 2


def test_reprocess_processing_conflict(client, auth_headers):
    from database.session import SessionLocal
    from modules.knowledge.model import (
        KNOWLEDGE_SOURCE_STATUS_PROCESSING,
        KNOWLEDGE_SOURCE_TYPE_URL,
        KnowledgeSource,
    )
    from modules.knowledge.repository import KnowledgeSourceRepository

    org_id = uuid.UUID(
        client.get("/api/v1/auth/me", headers=auth_headers).json()["organization"]["id"]
    )
    db = SessionLocal()
    try:
        source = KnowledgeSource(
            organization_id=org_id,
            name=f"Processing {uuid.uuid4().hex[:6]}",
            source_type=KNOWLEDGE_SOURCE_TYPE_URL,
            status=KNOWLEDGE_SOURCE_STATUS_PROCESSING,
            extra_data={"root_url": "https://example.com"},
        )
        KnowledgeSourceRepository.create(db, source)
        db.commit()
        source_id = source.id
    finally:
        db.close()

    response = client.post(
        f"/api/v1/knowledge/{source_id}/reprocess",
        headers=auth_headers,
    )
    assert response.status_code == 409, response.text

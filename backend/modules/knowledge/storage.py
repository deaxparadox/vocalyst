"""Knowledge-base file storage helpers."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from botocore.exceptions import ClientError
from fastapi import UploadFile

from common.logging import get_logger
from config.settings import settings
from modules.knowledge.exceptions import (
    KnowledgeConfigError,
    KnowledgeStorageError,
    KnowledgeValidationError,
)
from modules.knowledge.parser_service import ParserService
from modules.storage.s3_client import get_s3_client

log = get_logger("knowledge.storage")

_ALLOWED_EXTENSIONS = {".pdf", ".docx", ".pptx"}
_READ_CHUNK_SIZE = 1024 * 1024


def knowledge_local_storage_root() -> Path | None:
    raw = (settings.KNOWLEDGE_LOCAL_STORAGE_DIR or "").strip()
    if not raw:
        return None
    return Path(raw)


def knowledge_local_path(storage_key: str) -> Path | None:
    root = knowledge_local_storage_root()
    if root is None:
        return None
    return root / storage_key


def validate_knowledge_filename(filename: str) -> str:
    name = (filename or "").strip()
    if not name:
        raise KnowledgeValidationError("filename is required")

    suffix = Path(name).suffix.lower()
    if suffix not in _ALLOWED_EXTENSIONS:
        supported = ", ".join(sorted(ext.lstrip(".") for ext in _ALLOWED_EXTENSIONS))
        raise KnowledgeValidationError(
            f"Unsupported file type '{suffix or 'unknown'}' (supported: {supported})"
        )
    return name


def validate_knowledge_file_size(size_bytes: int) -> None:
    if size_bytes <= 0:
        raise KnowledgeValidationError("file is empty")
    if size_bytes > settings.KNOWLEDGE_MAX_UPLOAD_BYTES:
        raise KnowledgeValidationError(
            f"file exceeds maximum size of {settings.KNOWLEDGE_MAX_UPLOAD_BYTES} bytes"
        )


async def read_upload_with_limit(
    upload: UploadFile,
    *,
    max_bytes: int | None = None,
) -> bytes:
    """Read an upload in chunks, rejecting bodies larger than ``max_bytes``."""

    limit = max_bytes if max_bytes is not None else settings.KNOWLEDGE_MAX_UPLOAD_BYTES
    parts: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_READ_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise KnowledgeValidationError(
                f"file exceeds maximum size of {limit} bytes"
            )
        parts.append(chunk)
    data = b"".join(parts)
    validate_knowledge_file_size(len(data))
    return data


async def upload_knowledge_file(
    *,
    organization_id: uuid.UUID,
    source_id: uuid.UUID,
    filename: str,
    data: bytes,
    content_type: str | None,
) -> tuple[str, str]:
    """Upload file and return (storage_key, extracted_text).

    Text extraction runs in a thread to avoid blocking the event loop.
    The caller should cache the returned text so the file is not parsed twice.
    """
    validate_knowledge_file_size(len(data))
    safe_name = Path(validate_knowledge_filename(filename)).name
    storage_key = f"knowledge/{organization_id}/{source_id}/{safe_name}"

    mime = _guess_content_type(safe_name)
    # Validate parse compatibility and extract text (in thread — CPU-bound).
    extracted_text: str = await asyncio.to_thread(
        ParserService().extract_text, data, filename=safe_name, mime_type=mime
    )

    local_root = knowledge_local_storage_root()
    if local_root is not None:
        path = local_root / storage_key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        log.info(
            "knowledge.storage.uploaded_local",
            organization_id=str(organization_id),
            knowledge_source_id=str(source_id),
            storage_key=storage_key,
            path=str(path),
            size=len(data),
        )
        return storage_key, extracted_text

    bucket = settings.s3_knowledge_bucket
    if not bucket:
        raise KnowledgeConfigError(
            "Knowledge file storage is not configured "
            "(set KNOWLEDGE_LOCAL_STORAGE_DIR for local dev, or S3_KNOWLEDGE_BUCKET)"
        )

    s3 = get_s3_client()
    try:
        await s3.upload_bytes(
            data,
            storage_key,
            content_type=mime,
            bucket=bucket,
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"AccessDenied", "403", "InvalidAccessKeyId", "SignatureDoesNotMatch"}:
            raise KnowledgeStorageError(
                "S3 upload denied for the knowledge bucket — grant s3:PutObject to your "
                "IAM user, or set KNOWLEDGE_LOCAL_STORAGE_DIR for local development"
            ) from exc
        raise KnowledgeStorageError(f"S3 upload failed: {exc}") from exc

    log.info(
        "knowledge.storage.uploaded",
        organization_id=str(organization_id),
        knowledge_source_id=str(source_id),
        storage_key=storage_key,
        size=len(data),
    )
    return storage_key, extracted_text


async def read_knowledge_file(storage_key: str) -> tuple[bytes, str]:
    """Load an uploaded knowledge file from local disk or S3."""

    local_path = knowledge_local_path(storage_key)
    if local_path is not None:
        if not local_path.is_file():
            raise KnowledgeStorageError(f"local knowledge file not found: {storage_key}")
        filename = local_path.name
        return local_path.read_bytes(), _guess_content_type(filename)

    bucket = settings.s3_knowledge_bucket
    if not bucket:
        raise KnowledgeConfigError(
            "Knowledge file storage is not configured "
            "(set KNOWLEDGE_LOCAL_STORAGE_DIR for local dev, or S3_KNOWLEDGE_BUCKET)"
        )

    s3 = get_s3_client()
    try:
        return await s3.get_bytes(storage_key, bucket=bucket)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"AccessDenied", "403", "NoSuchKey", "404"}:
            raise KnowledgeStorageError(
                f"could not read knowledge file from S3 ({code}): {storage_key}"
            ) from exc
        raise KnowledgeStorageError(f"S3 download failed: {exc}") from exc


async def delete_knowledge_file(storage_key: str) -> None:
    """Best-effort delete of a knowledge upload from local disk or S3."""

    if not storage_key:
        return

    local_path = knowledge_local_path(storage_key)
    if local_path is not None:
        try:
            if local_path.is_file():
                local_path.unlink()
            log.info("knowledge.storage.deleted_local", storage_key=storage_key)
        except Exception:
            log.exception(
                "knowledge.storage.delete_failed_local",
                storage_key=storage_key,
            )
        return

    bucket = settings.s3_knowledge_bucket
    if not bucket:
        return
    s3 = get_s3_client()
    try:
        await s3.delete(storage_key, bucket=bucket)
        log.info("knowledge.storage.deleted", storage_key=storage_key, bucket=bucket)
    except Exception:
        log.exception(
            "knowledge.storage.delete_failed",
            storage_key=storage_key,
            bucket=bucket,
        )


def _guess_content_type(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return "application/pdf"
    if suffix == ".docx":
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if suffix == ".pptx":
        return "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    return "application/octet-stream"

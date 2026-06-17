"""Document text extraction for the Company Knowledge Base.

Supports PDF (PyMuPDF), DOCX (python-docx), and PPTX (python-pptx).
Returns plain extracted text only — no chunking or vector storage.
"""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from typing import Literal

from common.logging import get_logger
from modules.knowledge.exceptions import (
    ParserParseError,
    ParserUnsupportedFormatError,
)

log = get_logger("knowledge.parser")

DocumentFormat = Literal["pdf", "docx", "pptx"]

_EXTENSION_TO_FORMAT: dict[str, DocumentFormat] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".pptx": "pptx",
}

_MIME_TO_FORMAT: dict[str, DocumentFormat] = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
}

_SUPPORTED_FORMATS = frozenset(_EXTENSION_TO_FORMAT.values())


class ParserService:
    """Extract plain text from supported office document formats."""

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @staticmethod
    def supported_formats() -> frozenset[str]:
        return _SUPPORTED_FORMATS

    def extract_text(
        self,
        data: bytes,
        *,
        filename: str | None = None,
        mime_type: str | None = None,
    ) -> str:
        """Extract text from raw document bytes.

        Format is resolved from ``mime_type`` first, then ``filename``
        extension. Raises :class:`ParserUnsupportedFormatError` when the
        format cannot be determined or is not supported.
        """

        if not data:
            raise ParserParseError("document is empty")

        doc_format = self._resolve_format(filename=filename, mime_type=mime_type)
        log.debug(
            "knowledge.parser.extract_start",
            format=doc_format,
            filename=filename,
            byte_size=len(data),
        )

        try:
            if doc_format == "pdf":
                text = self._extract_pdf(data)
            elif doc_format == "docx":
                text = self._extract_docx(data)
            else:
                text = self._extract_pptx(data)
        except ParserParseError:
            raise
        except Exception as exc:
            log.exception(
                "knowledge.parser.extract_failed",
                format=doc_format,
                filename=filename,
            )
            raise ParserParseError(str(exc)) from exc

        normalized = self._normalize_text(text)
        log.info(
            "knowledge.parser.extracted",
            format=doc_format,
            filename=filename,
            char_count=len(normalized),
        )
        return normalized

    def extract_text_from_path(self, path: str | Path) -> str:
        """Read a file from disk and extract its text."""

        file_path = Path(path)
        data = file_path.read_bytes()
        return self.extract_text(data, filename=file_path.name)

    # ------------------------------------------------------------------
    # Format resolution
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_format(
        *,
        filename: str | None,
        mime_type: str | None,
    ) -> DocumentFormat:
        mime = (mime_type or "").split(";", 1)[0].strip().lower()
        if mime in _MIME_TO_FORMAT:
            return _MIME_TO_FORMAT[mime]

        if filename:
            suffix = Path(filename).suffix.lower()
            if suffix in _EXTENSION_TO_FORMAT:
                return _EXTENSION_TO_FORMAT[suffix]

        raise ParserUnsupportedFormatError(
            "Could not determine document format from mime type or filename"
        )

    # ------------------------------------------------------------------
    # Per-format extractors
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_pdf(data: bytes) -> str:
        import fitz

        doc = fitz.open(stream=data, filetype="pdf")
        try:
            if doc.page_count == 0:
                return ""
            parts: list[str] = []
            for page in doc:
                page_text = page.get_text().strip()
                if page_text:
                    parts.append(page_text)
            return "\n\n".join(parts)
        finally:
            doc.close()

    @staticmethod
    def _extract_docx(data: bytes) -> str:
        from docx import Document

        document = Document(BytesIO(data))
        parts: list[str] = []

        for paragraph in document.paragraphs:
            text = paragraph.text.strip()
            if text:
                parts.append(text)

        for table in document.tables:
            for row in table.rows:
                for cell in row.cells:
                    text = cell.text.strip()
                    if text:
                        parts.append(text)

        return "\n".join(parts)

    @staticmethod
    def _extract_pptx(data: bytes) -> str:
        from pptx import Presentation

        presentation = Presentation(BytesIO(data))
        parts: list[str] = []

        for slide in presentation.slides:
            for shape in slide.shapes:
                ParserService._collect_pptx_shape_text(shape, parts)

        return "\n".join(parts)

    @staticmethod
    def _collect_pptx_shape_text(shape: object, parts: list[str]) -> None:
        text_frame = getattr(shape, "text_frame", None)
        if text_frame is not None:
            for paragraph in text_frame.paragraphs:
                text = paragraph.text.strip()
                if text:
                    parts.append(text)
            return

        if hasattr(shape, "text"):
            text = str(getattr(shape, "text") or "").strip()
            if text:
                parts.append(text)

        if getattr(shape, "shape_type", None) == 6:  # MSO_SHAPE_TYPE.GROUP
            for child in getattr(shape, "shapes", []):
                ParserService._collect_pptx_shape_text(child, parts)

    # ------------------------------------------------------------------
    # Normalization
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_text(text: str) -> str:
        """Collapse excessive whitespace while preserving paragraph breaks."""

        cleaned = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not cleaned:
            return ""
        # Collapse runs of blank lines to a single blank line.
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        # Collapse horizontal whitespace within lines.
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in cleaned.split("\n")]
        return "\n".join(lines).strip()

"""Unit tests for :mod:`modules.knowledge.parser_service`."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest

from modules.knowledge.exceptions import (
    ParserParseError,
    ParserUnsupportedFormatError,
)
from modules.knowledge.parser_service import ParserService


pytestmark = pytest.mark.unit

PARSER = ParserService()


def _make_pdf(text: str) -> bytes:
    import fitz

    doc = fitz.open()
    try:
        page = doc.new_page()
        page.insert_text((72, 72), text)
        return doc.tobytes()
    finally:
        doc.close()


def _make_docx(text: str) -> bytes:
    from docx import Document

    buf = BytesIO()
    document = Document()
    document.add_paragraph(text)
    document.save(buf)
    return buf.getvalue()


def _make_docx_with_table(cell_text: str) -> bytes:
    from docx import Document

    buf = BytesIO()
    document = Document()
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = cell_text
    document.save(buf)
    return buf.getvalue()


def _make_pptx(body_text: str) -> bytes:
    from pptx import Presentation

    buf = BytesIO()
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "Knowledge Title"
    slide.placeholders[1].text = body_text
    presentation.save(buf)
    return buf.getvalue()


def test_supported_formats():
    assert PARSER.supported_formats() == frozenset({"pdf", "docx", "pptx"})


def test_extract_pdf_by_extension():
    data = _make_pdf("Hello from PDF")
    text = PARSER.extract_text(data, filename="notes.pdf")
    assert "Hello from PDF" in text


def test_extract_pdf_by_mime_type():
    data = _make_pdf("MIME PDF content")
    text = PARSER.extract_text(
        data,
        mime_type="application/pdf",
    )
    assert "MIME PDF content" in text


def test_extract_docx_paragraphs():
    data = _make_docx("First paragraph.\nSecond line.")
    text = PARSER.extract_text(data, filename="brief.docx")
    assert "First paragraph." in text
    assert "Second line." in text


def test_extract_docx_table_cells():
    data = _make_docx_with_table("Table cell value")
    text = PARSER.extract_text(data, filename="table.docx")
    assert "Table cell value" in text


def test_extract_pptx_slide_text():
    data = _make_pptx("Slide body content")
    text = PARSER.extract_text(data, filename="deck.pptx")
    assert "Knowledge Title" in text
    assert "Slide body content" in text


def test_extract_text_from_path(tmp_path: Path):
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(_make_pdf("Path based extraction"))
    text = PARSER.extract_text_from_path(pdf_path)
    assert "Path based extraction" in text


def test_unsupported_extension_raises():
    with pytest.raises(ParserUnsupportedFormatError, match="Could not determine"):
        PARSER.extract_text(b"not a real file", filename="notes.txt")


def test_unsupported_mime_raises():
    with pytest.raises(ParserUnsupportedFormatError):
        PARSER.extract_text(b"data", mime_type="text/plain")


def test_empty_document_raises():
    with pytest.raises(ParserParseError, match="empty"):
        PARSER.extract_text(b"", filename="empty.pdf")


def test_corrupt_pdf_raises():
    with pytest.raises(ParserParseError):
        PARSER.extract_text(b"%PDF-not-valid", filename="broken.pdf")


def test_normalizes_excessive_blank_lines():
    raw = "Line one\n\n\n\n\nLine two"
    assert PARSER._normalize_text(raw) == "Line one\n\nLine two"


def test_mime_type_with_charset_parameter():
    data = _make_docx("Charset mime")
    text = PARSER.extract_text(
        data,
        mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document; charset=binary",
    )
    assert "Charset mime" in text

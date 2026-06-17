"""Token-aware text chunking for the Company Knowledge Base.

Splits raw text into overlapping chunks sized for embedding / retrieval.
Uses tiktoken and prefers paragraph and sentence boundaries over hard
token cuts when possible.
"""

from __future__ import annotations

import re
from typing import Iterable

from common.logging import get_logger

log = get_logger("knowledge.chunking")

DEFAULT_CHUNK_SIZE = 800
DEFAULT_CHUNK_OVERLAP = 150
DEFAULT_ENCODING_NAME = "cl100k_base"

_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n+")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


class ChunkingService:
    """Split raw text into token-bounded chunks with overlap."""

    def __init__(
        self,
        *,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        overlap: int = DEFAULT_CHUNK_OVERLAP,
        encoding_name: str = DEFAULT_ENCODING_NAME,
    ) -> None:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        if overlap < 0:
            raise ValueError("overlap must be non-negative")
        if overlap >= chunk_size:
            raise ValueError("overlap must be smaller than chunk_size")

        import tiktoken

        self.chunk_size = chunk_size
        self.overlap = overlap
        self._encoding = tiktoken.get_encoding(encoding_name)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def count_tokens(self, text: str) -> int:
        return len(self._encoding.encode(text))

    def chunk_text(self, text: str) -> list[str]:
        """Split ``text`` into overlapping chunks.

        Returns an empty list for blank input. Text that already fits in
        one chunk is returned as a single-item list.
        """

        normalized = self._normalize_text(text)
        if not normalized:
            return []

        if self.count_tokens(normalized) <= self.chunk_size:
            return [normalized]

        segments = self._segment_text(normalized)
        chunks = self._pack_segments(segments)

        log.debug(
            "knowledge.chunking.complete",
            input_chars=len(normalized),
            chunk_count=len(chunks),
            chunk_size=self.chunk_size,
            overlap=self.overlap,
        )
        return chunks

    # ------------------------------------------------------------------
    # Segmentation
    # ------------------------------------------------------------------

    def _segment_text(self, text: str) -> list[str]:
        """Break text into paragraph/sentence sized units."""

        segments: list[str] = []
        for paragraph in self._split_paragraphs(text):
            if self.count_tokens(paragraph) <= self.chunk_size:
                segments.append(paragraph)
                continue

            sentences = self._split_sentences(paragraph)
            if len(sentences) <= 1:
                segments.extend(self._hard_split(paragraph))
                continue

            for sentence in sentences:
                if self.count_tokens(sentence) <= self.chunk_size:
                    segments.append(sentence)
                else:
                    segments.extend(self._hard_split(sentence))
        return segments

    @staticmethod
    def _split_paragraphs(text: str) -> list[str]:
        return [part.strip() for part in _PARAGRAPH_SPLIT.split(text) if part.strip()]

    @staticmethod
    def _split_sentences(paragraph: str) -> list[str]:
        parts = [part.strip() for part in _SENTENCE_SPLIT.split(paragraph) if part.strip()]
        return parts or [paragraph.strip()]

    def _hard_split(self, text: str) -> list[str]:
        """Token-split text that cannot be divided on natural boundaries."""

        tokens = self._encoding.encode(text)
        if len(tokens) <= self.chunk_size:
            return [text]

        chunks: list[str] = []
        start = 0
        stride = self.chunk_size - self.overlap
        while start < len(tokens):
            end = min(start + self.chunk_size, len(tokens))
            chunk_tokens = tokens[start:end]
            chunks.append(self._encoding.decode(chunk_tokens))
            if end >= len(tokens):
                break
            start += stride
        return chunks

    # ------------------------------------------------------------------
    # Packing
    # ------------------------------------------------------------------

    def _pack_segments(self, segments: Iterable[str]) -> list[str]:
        chunks: list[str] = []
        buffer: list[str] = []

        for segment in segments:
            if not buffer:
                if self.count_tokens(segment) > self.chunk_size:
                    chunks.extend(self._hard_split(segment))
                else:
                    buffer = [segment]
                continue

            candidate = self._join_segments(buffer + [segment])
            if self.count_tokens(candidate) <= self.chunk_size:
                buffer.append(segment)
                continue

            chunks.append(self._join_segments(buffer))
            buffer = self._start_buffer_with_overlap(chunks[-1], segment)

        if buffer:
            chunks.append(self._join_segments(buffer))

        return [chunk.strip() for chunk in chunks if chunk.strip()]

    def _start_buffer_with_overlap(self, previous_chunk: str, segment: str) -> list[str]:
        prefix = self._overlap_prefix(previous_chunk)
        if not prefix:
            return [segment]

        combined = self._join_segments([prefix, segment])
        if self.count_tokens(combined) <= self.chunk_size:
            return [prefix, segment]

        # Overlap + next segment is too large — keep the segment whole and
        # trim the prefix until the pair fits (or drop prefix entirely).
        while prefix and self.count_tokens(self._join_segments([prefix, segment])) > self.chunk_size:
            prefix = self._shrink_prefix(prefix)
        return [prefix, segment] if prefix else [segment]

    def _overlap_prefix(self, chunk: str) -> str:
        tokens = self._encoding.encode(chunk)
        if not tokens:
            return ""
        tail_count = min(self.overlap, len(tokens))
        tail_tokens = tokens[-tail_count:]
        tail_text = self._encoding.decode(tail_tokens)
        return self._snap_to_boundary_start(tail_text)

    def _shrink_prefix(self, prefix: str) -> str:
        tokens = self._encoding.encode(prefix)
        if len(tokens) <= 1:
            return ""
        shrunk = self._encoding.decode(tokens[len(tokens) // 2 :])
        return self._snap_to_boundary_start(shrunk)

    def _snap_to_boundary_start(self, text: str) -> str:
        """Drop a leading partial sentence/paragraph from an overlap slice."""

        if not text:
            return ""

        match = re.search(r"(?:\n\n|\n|(?<=[.!?])\s+)", text)
        if match and match.start() > 0:
            return text[match.end() :].lstrip()
        return text.lstrip()

    @staticmethod
    def _join_segments(parts: list[str]) -> str:
        if not parts:
            return ""
        if len(parts) == 1:
            return parts[0]
        # Paragraphs already contain newlines; shorter units are sentences.
        return "\n\n".join(part.strip() for part in parts if part.strip())

    @staticmethod
    def _normalize_text(text: str) -> str:
        cleaned = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not cleaned:
            return ""
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in cleaned.split("\n")]
        return "\n".join(lines).strip()

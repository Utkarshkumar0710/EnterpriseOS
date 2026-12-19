"""Document upload validation, safe storage path generation, extraction, and chunking."""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.ids import uuid7


class DocumentValidationError(ValueError):
    """Raised when uploaded document validation or extraction fails."""

ALLOWED_MIME_TYPES: frozenset[str] = frozenset({"application/pdf", "text/plain"})
_MIME_TO_EXT: dict[str, str] = {
    "application/pdf": "pdf",
    "text/plain": "txt",
}
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_WORD_RE = re.compile(r"\S+")


@dataclass(frozen=True, slots=True)
class ValidatedUpload:
    """Result of validating raw upload bytes and metadata."""

    file_name: str
    mime_type: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True, slots=True)
class ExtractedPage:
    """Normalized text extracted from a single logical page."""

    page_number: int
    text: str


@dataclass(frozen=True, slots=True)
class TextChunk:
    """Chunked document segment ready for embedding and DB persistence."""

    chunk_index: int
    content: str
    page_number: int
    token_count: int


def sanitize_filename(file_name: str) -> str:
    """Strip path traversal components and control characters from a display filename."""
    cleaned = file_name.replace("\\", "/").split("/")[-1]
    cleaned = _CONTROL_CHAR_RE.sub("", cleaned).strip().strip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or "document"


def normalize_text(text: str) -> str:
    """Normalize line endings, control characters, and excessive whitespace."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = _CONTROL_CHAR_RE.sub("", normalized)
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in normalized.split("\n")]
    joined = "\n".join(lines)
    joined = _MULTI_NEWLINE_RE.sub("\n\n", joined)
    return joined.strip()


def count_tokens(text: str) -> int:
    """Count whitespace-delimited word tokens deterministically."""
    return len(_WORD_RE.findall(text))


class DocumentProcessor:
    """Validates uploads, generates safe storage paths, extracts text, and chunks pages."""

    def __init__(
        self,
        *,
        max_upload_bytes: int = 10 * 1024 * 1024,
        target_tokens: int = 400,
        overlap_tokens: int = 64,
    ) -> None:
        if max_upload_bytes <= 0:
            raise ValueError("max_upload_bytes must be positive.")
        if target_tokens <= 0:
            raise ValueError("target_tokens must be positive.")
        if overlap_tokens < 0 or overlap_tokens >= target_tokens:
            raise ValueError("overlap_tokens must satisfy 0 <= overlap_tokens < target_tokens.")
        self.max_upload_bytes = max_upload_bytes
        self.target_tokens = target_tokens
        self.overlap_tokens = overlap_tokens

    def validate_upload(
        self,
        *,
        file_name: str,
        mime_type: str,
        content: bytes,
    ) -> ValidatedUpload:
        """Validate MIME type, size bounds, magic bytes/UTF-8, and compute SHA-256."""
        normalized_mime = mime_type.strip().lower()
        if normalized_mime not in ALLOWED_MIME_TYPES:
            raise DocumentValidationError(
                f"Unsupported file MIME type '{mime_type}'. Allowed: application/pdf, text/plain."
            )
        size_bytes = len(content)
        if size_bytes <= 0:
            raise DocumentValidationError("Uploaded file must not be empty.")
        if size_bytes > self.max_upload_bytes:
            raise DocumentValidationError(
                f"Uploaded file exceeds maximum allowed size of {self.max_upload_bytes} bytes."
            )

        if normalized_mime == "application/pdf":
            if not content.lstrip().startswith(b"%PDF-"):
                raise DocumentValidationError("Invalid PDF file signature.")
        else:
            if b"\x00" in content:
                raise DocumentValidationError("Text files must not contain NUL bytes.")
            try:
                content.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise DocumentValidationError("Text file must be valid UTF-8.") from exc

        safe_name = sanitize_filename(file_name)
        sha256 = hashlib.sha256(content).hexdigest()
        return ValidatedUpload(
            file_name=safe_name,
            mime_type=normalized_mime,
            size_bytes=size_bytes,
            sha256=sha256,
        )

    def build_safe_storage_path(
        self,
        *,
        storage_root: Path,
        version_group_id: uuid.UUID,
        mime_type: str,
    ) -> tuple[str, Path]:
        """Generate a server-side UUID storage path guaranteed to stay inside storage_root."""
        ext = _MIME_TO_EXT.get(mime_type.strip().lower())
        if ext is None:
            raise DocumentValidationError(f"Unsupported MIME type for storage: {mime_type}")
        root_resolved = storage_root.resolve()
        relative = Path(str(version_group_id)) / f"{uuid7()}.{ext}"
        target_resolved = (root_resolved / relative).resolve()
        if not target_resolved.is_relative_to(root_resolved):
            raise DocumentValidationError(
                "Resolved storage path escapes configured storage root."
            )
        return relative.as_posix(), target_resolved

    def extract_pages(self, *, content: bytes, mime_type: str) -> list[ExtractedPage]:
        """Extract normalized text pages from validated PDF or TXT bytes."""
        normalized_mime = mime_type.strip().lower()
        if normalized_mime == "text/plain":
            try:
                decoded = content.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise DocumentValidationError("Text file must be valid UTF-8.") from exc
            cleaned = normalize_text(decoded)
            if not cleaned:
                raise DocumentValidationError("Document contains no extractable text.")
            return [ExtractedPage(page_number=1, text=cleaned)]

        if normalized_mime == "application/pdf":
            try:
                reader = PdfReader(BytesIO(content))
            except (PdfReadError, Exception) as exc:
                raise DocumentValidationError("Malformed or unreadable PDF document.") from exc

            if reader.is_encrypted:
                raise DocumentValidationError("Encrypted PDF documents are not supported.")

            pages: list[ExtractedPage] = []
            for idx, page in enumerate(reader.pages, start=1):
                try:
                    raw_text = page.extract_text() or ""
                except Exception as exc:
                    raise DocumentValidationError(
                        f"Failed to extract text from PDF page {idx}."
                    ) from exc
                cleaned = normalize_text(raw_text)
                if cleaned:
                    pages.append(ExtractedPage(page_number=idx, text=cleaned))

            if not pages:
                raise DocumentValidationError("PDF document contains no extractable text.")
            return pages

        raise DocumentValidationError(f"Unsupported MIME type: {mime_type}")

    def _split_into_units(self, text: str) -> list[str]:
        """Split text into paragraphs/sentences/word-groups without splitting mid-word."""
        units: list[str] = []
        for para in text.split("\n\n"):
            para = para.strip()
            if not para:
                continue
            if count_tokens(para) <= self.target_tokens:
                units.append(para)
                continue
            for sentence in _SENTENCE_SPLIT_RE.split(para):
                sentence = sentence.strip()
                if not sentence:
                    continue
                if count_tokens(sentence) <= self.target_tokens:
                    units.append(sentence)
                else:
                    words = _WORD_RE.findall(sentence)
                    slice_size = max(1, self.target_tokens - self.overlap_tokens)
                    for start in range(0, len(words), slice_size):
                        slice_words = words[start : start + slice_size]
                        if slice_words:
                            units.append(" ".join(slice_words))
        return units

    def chunk_pages(self, pages: Sequence[ExtractedPage]) -> list[TextChunk]:
        """Chunk extracted pages near target_tokens with overlap_tokens, preserving pages."""
        chunks: list[TextChunk] = []
        overlap_words: list[str] = []

        for page in pages:
            units = self._split_into_units(page.text)
            if not units:
                continue

            current_words: list[str] = list(overlap_words)
            for unit in units:
                unit_words = _WORD_RE.findall(unit)
                if not unit_words:
                    continue
                if current_words and len(current_words) + len(unit_words) > self.target_tokens:
                    content = " ".join(current_words).strip()
                    if content:
                        chunks.append(
                            TextChunk(
                                chunk_index=len(chunks),
                                content=content,
                                page_number=page.page_number,
                                token_count=len(current_words),
                            )
                        )
                    tail = (
                        current_words[-self.overlap_tokens :]
                        if self.overlap_tokens > 0
                        else []
                    )
                    current_words = [*tail, *unit_words]
                else:
                    current_words.extend(unit_words)

            if current_words:
                # Avoid emitting a duplicate chunk that consists solely of prior overlap
                if not chunks or len(current_words) > len(overlap_words):
                    content = " ".join(current_words).strip()
                    if content:
                        chunks.append(
                            TextChunk(
                                chunk_index=len(chunks),
                                content=content,
                                page_number=page.page_number,
                                token_count=len(current_words),
                            )
                        )
                overlap_words = (
                    current_words[-self.overlap_tokens :] if self.overlap_tokens > 0 else []
                )

        if not chunks:
            raise DocumentValidationError("Document produced zero valid text chunks.")
        return chunks

    def process_bytes(
        self, *, file_name: str, mime_type: str, content: bytes
    ) -> tuple[ValidatedUpload, list[ExtractedPage], list[TextChunk]]:
        """Validate, extract, normalize, and chunk an uploaded document in one pass."""
        validated = self.validate_upload(
            file_name=file_name,
            mime_type=mime_type,
            content=content,
        )
        pages = self.extract_pages(content=content, mime_type=validated.mime_type)
        chunks = self.chunk_pages(pages)
        return validated, pages, chunks

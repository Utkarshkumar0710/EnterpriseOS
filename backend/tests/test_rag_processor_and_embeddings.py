"""Unit tests for EmbeddingProvider and DocumentProcessor (no DB required)."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from app.core.config import Settings
from app.core.ids import uuid7
from app.rag.embeddings import (
    DeterministicOfflineEmbedder,
    EmbeddingUnavailableError,
    SentenceTransformerEmbedder,
    get_embedding_provider,
)
from app.rag.processor import (
    DocumentProcessor,
    DocumentValidationError,
    count_tokens,
    sanitize_filename,
)
from pypdf import PdfWriter


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _make_pdf_with_pages(page_texts: list[str]) -> bytes:
    """Build a valid multi-page PDF with embedded Type1 Helvetica text streams."""
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"<< /Type /Catalog /Pages 2 0 R >>")
    pages_id = add_obj(b"")  # placeholder
    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids: list[int] = []

    for text in page_texts:
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_data = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii")
        content_id = add_obj(
            f"<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>".encode(
                "ascii"
            )
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode(
        "ascii"
    )
    assert catalog_id == 1

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("ascii"))
        buf.extend(obj)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(buf)


def test_deterministic_embedder_dimensions_normalization_and_empty_text() -> None:
    """Verify 384-dim unit vectors, determinism, empty-text guard, and overlap sensitivity."""
    embedder = DeterministicOfflineEmbedder()
    assert embedder.dimension == 384

    v1 = embedder.embed_text("Enterprise password rotation and MFA security policy.")
    v2 = embedder.embed_text("Enterprise password rotation and MFA security policy.")
    v_related = embedder.embed_text("Password rotation policy and MFA requirements.")
    v_unrelated = embedder.embed_text("Cafeteria lunch menu for Tuesday.")
    v_empty = embedder.embed_text("   \n\t  ")

    for vec in (v1, v_related, v_unrelated, v_empty):
        assert len(vec) == 384
        norm = math.sqrt(sum(x * x for x in vec))
        assert norm == pytest.approx(1.0, abs=1e-6)

    assert v1 == v2
    assert _cosine(v1, v_related) > _cosine(v1, v_unrelated)


def test_sentence_transformer_adapter_never_downloads_offline() -> None:
    """Verify optional SentenceTransformer adapter fails closed without downloading."""
    adapter = SentenceTransformerEmbedder(model_name="nonexistent-local-model")
    with pytest.raises(EmbeddingUnavailableError):
        adapter.embed_text("hello")

    settings = Settings()
    provider = get_embedding_provider(settings)
    assert isinstance(provider, DeterministicOfflineEmbedder)


def test_document_processor_validation_path_safety_and_chunking(tmp_path: Path) -> None:
    """Verify PDF/TXT validation, path traversal guard, chunking, and page preservation."""
    processor = DocumentProcessor(max_upload_bytes=50_000, target_tokens=400, overlap_tokens=64)

    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("C:\\fakepath\\secret\x00.pdf") == "secret.pdf"

    rel, resolved = processor.build_safe_storage_path(
        storage_root=tmp_path,
        version_group_id=uuid7(),
        mime_type="application/pdf",
    )
    assert resolved.is_relative_to(tmp_path.resolve())
    assert rel.endswith(".pdf")

    # Reject invalid MIME, empty, oversized, bad PDF magic, invalid UTF-8, NUL bytes
    with pytest.raises(DocumentValidationError):
        processor.validate_upload(
            file_name="script.exe",
            mime_type="application/octet-stream",
            content=b"abc",
        )
    with pytest.raises(DocumentValidationError):
        processor.validate_upload(file_name="empty.txt", mime_type="text/plain", content=b"")
    with pytest.raises(DocumentValidationError):
        processor.validate_upload(
            file_name="big.txt",
            mime_type="text/plain",
            content=b"a" * 50_001,
        )
    with pytest.raises(DocumentValidationError):
        processor.validate_upload(
            file_name="fake.pdf",
            mime_type="application/pdf",
            content=b"NOT_A_PDF",
        )
    with pytest.raises(DocumentValidationError):
        processor.validate_upload(
            file_name="bad.txt",
            mime_type="text/plain",
            content=b"\xff\xfe\x00",
        )

    # Reject encrypted PDF
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("secret123")
    from io import BytesIO

    enc_buf = BytesIO()
    writer.write(enc_buf)
    with pytest.raises(DocumentValidationError):
        processor.extract_pages(content=enc_buf.getvalue(), mime_type="application/pdf")

    # Multi-page PDF extraction preserves page numbers
    pdf_bytes = _make_pdf_with_pages(
        [
            "Page one covers VPN access and corporate device security.",
            "Page two covers expense reimbursement and travel approval.",
        ]
    )
    _, pdf_pages, pdf_chunks = processor.process_bytes(
        file_name="handbook.pdf",
        mime_type="application/pdf",
        content=pdf_bytes,
    )
    assert [p.page_number for p in pdf_pages] == [1, 2]
    assert {c.page_number for c in pdf_chunks} == {1, 2}

    # Long TXT chunking targets ~400 tokens with 64-token overlap and no mid-word splits
    words = [f"word{i}" for i in range(950)]
    long_txt = " ".join(words).encode("utf-8")
    _, txt_pages, txt_chunks = processor.process_bytes(
        file_name="long_policy.txt",
        mime_type="text/plain",
        content=long_txt,
    )
    assert len(txt_pages) == 1
    assert len(txt_chunks) >= 3
    for idx, chunk in enumerate(txt_chunks):
        assert chunk.chunk_index == idx
        assert chunk.page_number == 1
        assert chunk.token_count == count_tokens(chunk.content)
        assert chunk.token_count <= 400
    # Verify overlap between chunk 0 tail and chunk 1 head
    c0_words = txt_chunks[0].content.split()
    c1_words = txt_chunks[1].content.split()
    assert c0_words[-64:] == c1_words[:64]

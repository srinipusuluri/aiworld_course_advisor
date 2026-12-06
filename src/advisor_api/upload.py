"""Résumé / LinkedIn-export upload: type sniffing by magic bytes, pypdf text extraction. The file itself is never stored."""
from __future__ import annotations

import io
import re

PDF_MAGIC = b"%PDF-"


class UploadError(ValueError):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


def extract_text(data: bytes, filename: str | None, max_bytes: int, max_pages: int = 30) -> str:
    if len(data) > max_bytes:
        raise UploadError("too_large", f"file exceeds {max_bytes // (1024 * 1024)} MB", 413)
    if not data:
        raise UploadError("empty", "file is empty")
    name = (filename or "").lower()
    if data.startswith(PDF_MAGIC):
        if not name.endswith(".pdf"):
            raise UploadError("type_mismatch", "PDF content needs a .pdf name")
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise UploadError("encrypted", "encrypted PDFs are not supported")
            text = "\n".join((p.extract_text() or "") for p in reader.pages[:max_pages])
        except UploadError:
            raise
        except Exception:
            raise UploadError("bad_pdf", "could not read this PDF") from None
    elif name.endswith((".txt", ".md", ".markdown")):
        if b"\x00" in data[:4096] or data[:4] in (b"PK\x03\x04", b"\x7fELF", b"MZ\x90\x00") or data[:2] == b"MZ":
            raise UploadError("type_mismatch", "file content is not text")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = data.decode("latin-1")
            except Exception:
                raise UploadError("bad_text", "could not decode text") from None
    else:
        raise UploadError("unsupported_type", "upload a PDF, .txt or .md file", 415)
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) < 30:
        raise UploadError("no_text", "no readable text found (scanned PDFs are not supported)", 422)
    return text

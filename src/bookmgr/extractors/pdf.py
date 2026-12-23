from __future__ import annotations

from pathlib import Path
import fitz  # PyMuPDF
from bookmgr.models import ExtractedMetadata


def extract_pdf(path: Path) -> ExtractedMetadata:
    title = ""
    authors: list[str] = []
    tags: list[str] = []
    description: str | None = None
    page_count: int | None = None
    cover_bytes: bytes | None = None

    try:
        with fitz.open(path) as doc:
            page_count = doc.page_count
            meta = doc.metadata or {}
            title = (meta.get("title") or "").strip()
            author_raw = (meta.get("author") or "").strip()
            if author_raw:
                authors = [a.strip() for a in author_raw.replace(";", ",").split(",") if a.strip()]
            subject = (meta.get("subject") or "").strip()
            if subject:
                description = subject
            keywords = (meta.get("keywords") or "").strip()
            if keywords:
                tags = [k.strip() for k in keywords.replace(";", ",").split(",") if k.strip()]

            if page_count > 0:
                page = doc.load_page(0)
                zoom = 360 / max(page.rect.width, 1)
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                cover_bytes = pix.tobytes("png")
    except Exception:
        pass

    return ExtractedMetadata(
        title=title,
        authors=authors,
        tags=tags,
        description=description,
        page_count=page_count,
        cover_bytes=cover_bytes,
    )

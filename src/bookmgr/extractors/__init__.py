from __future__ import annotations

import re
from pathlib import Path

from bookmgr.extractors.epub import extract_epub
from bookmgr.extractors.pdf import extract_pdf
from bookmgr.models import ExtractedMetadata


def parse_filename_fallback(path: Path) -> tuple[str, list[str]]:
    stem = path.stem.strip()
    if " - " in stem:
        author_part, title_part = stem.split(" - ", 1)
        return title_part.strip(), [author_part.strip()]
    return re.sub(r"[_]+", " ", stem).strip(), []


def extract_metadata(path: Path) -> ExtractedMetadata:
    ext = path.suffix.lower()
    if ext == ".epub":
        meta = extract_epub(path)
    elif ext == ".pdf":
        meta = extract_pdf(path)
    else:
        raise ValueError(f"Unsupported format: {ext}")

    if not meta.title.strip():
        title, authors = parse_filename_fallback(path)
        meta.title = title
        if not meta.authors:
            meta.authors = authors
    return meta

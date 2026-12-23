from __future__ import annotations

import posixpath
import re
import zipfile
from pathlib import Path
from lxml import etree
from bookmgr.models import ExtractedMetadata

XML_PARSER = etree.XMLParser(recover=True, resolve_entities=False)
DC_NS = "http://purl.org/dc/elements/1.1/"
OPF_NS = "http://www.idpf.org/2007/opf"
CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"


def _strip_html(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = re.sub(r"<[^>]+>", " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or None


def extract_epub(path: Path) -> ExtractedMetadata:
    title = ""
    authors: list[str] = []
    tags: list[str] = []
    description: str | None = None
    publisher: str | None = None
    published_date: str | None = None
    language: str | None = None
    isbn: str | None = None
    cover_bytes: bytes | None = None

    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if "META-INF/container.xml" not in names:
                return ExtractedMetadata(title="")

            container = etree.fromstring(zf.read("META-INF/container.xml"), parser=XML_PARSER)
            rootfile = container.find(f".//{{{CONTAINER_NS}}}rootfile")
            if rootfile is None:
                rootfile = container.find(".//rootfile")
            if rootfile is None or not rootfile.get("full-path"):
                return ExtractedMetadata(title="")

            opf_path = rootfile.get("full-path", "")
            opf_dir = posixpath.dirname(opf_path)
            opf = etree.fromstring(zf.read(opf_path), parser=XML_PARSER)

            def dc_texts(tag: str) -> list[str]:
                vals = [el.text.strip() for el in opf.findall(f".//{{{DC_NS}}}{tag}") if el.text and el.text.strip()]
                if not vals:
                    vals = [el.text.strip() for el in opf.findall(f".//{tag}") if el.text and el.text.strip()]
                return vals

            titles = dc_texts("title")
            if titles:
                title = titles[0]
            authors = dc_texts("creator")
            tags = dc_texts("subject")
            descs = dc_texts("description")
            if descs:
                description = _strip_html(descs[0])
            pubs = dc_texts("publisher")
            if pubs:
                publisher = pubs[0]
            dates = dc_texts("date")
            if dates:
                published_date = dates[0][:10]
            langs = dc_texts("language")
            if langs:
                language = langs[0]

            for ident in opf.findall(f".//{{{DC_NS}}}identifier"):
                text = (ident.text or "").strip()
                scheme = ident.get(f"{{{OPF_NS}}}scheme", "").lower()
                if "isbn" in scheme or re.match(r"^(97[89])?\d{9}[\dX]$", text.replace("-", "")):
                    isbn = text
                    break

            # Locate cover image
            cover_id = None
            for meta_el in opf.findall(".//meta"):
                if meta_el.get("name") == "cover" and meta_el.get("content"):
                    cover_id = meta_el.get("content")
                    break

            cover_href = None
            for item in opf.findall(f".//{{{OPF_NS}}}item") + opf.findall(".//item"):
                props = item.get("properties", "")
                media = item.get("media-type", "")
                item_id = item.get("id", "")
                href = item.get("href", "")
                if "cover-image" in props:
                    cover_href = href
                    break
                if cover_id and item_id == cover_id and media.startswith("image/"):
                    cover_href = href
                    break
                if not cover_href and "cover" in item_id.lower() and media.startswith("image/"):
                    cover_href = href

            if cover_href:
                resolved = posixpath.normpath(posixpath.join(opf_dir, cover_href))
                if resolved in names:
                    cover_bytes = zf.read(resolved)
    except Exception:
        pass

    return ExtractedMetadata(
        title=title,
        authors=authors,
        tags=tags,
        description=description,
        publisher=publisher,
        published_date=published_date,
        language=language,
        isbn=isbn,
        cover_bytes=cover_bytes,
    )

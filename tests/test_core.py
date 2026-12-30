from __future__ import annotations

import zipfile
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from bookmgr.config import Config
from bookmgr.core import LibraryService
from bookmgr.models import ReadStatus
from bookmgr.web.app import create_app


def _make_pdf(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Hello BookMgr PDF")
    doc.set_metadata({"title": "Sample PDF Book", "author": "Ada Lovelace", "keywords": "math, cs"})
    doc.save(path)
    doc.close()


def _make_epub(path: Path) -> None:
    container = """<?xml version="1.0"?>
    <container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
      <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
    </container>"""
    opf = """<?xml version="1.0" encoding="utf-8"?>
    <package xmlns="http://www.idpf.org/2007/opf" version="3.0">
      <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
        <dc:title>Sample EPUB Book</dc:title>
        <dc:creator>Grace Hopper</dc:creator>
        <dc:subject>compilers</dc:subject>
        <dc:description>A test ebook.</dc:description>
      </metadata>
    </package>"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", container)
        zf.writestr("OEBPS/content.opf", opf)


def test_import_search_edit_and_web(tmp_path: Path) -> None:
    cfg = Config(library_path=tmp_path / "lib")
    svc = LibraryService(cfg)
    svc.init_library()

    pdf_path = tmp_path / "sample.pdf"
    epub_path = tmp_path / "sample.epub"
    _make_pdf(pdf_path)
    _make_epub(epub_path)

    b1, created1 = svc.add_file(pdf_path)
    b1_dupe, created_dupe = svc.add_file(pdf_path)
    b2, created2 = svc.add_file(epub_path)

    assert created1 is True
    assert created_dupe is False
    assert b1.id == b1_dupe.id
    assert b1.has_cover is True
    assert created2 is True

    assert len(svc.search_books("Hopper")) == 1
    assert len(svc.list_books(fmt="pdf")) == 1

    updated = svc.update_book(b2.id[:8], status=ReadStatus.READING, rating=5)
    assert updated.read_status == ReadStatus.READING
    assert updated.rating == 5

    report = svc.check_integrity()
    assert report["missing_files"] == []
    assert report["hash_mismatches"] == []

    client = TestClient(create_app(svc))
    assert client.get("/").status_code == 200
    assert len(client.get("/api/books").json()) == 2
    assert client.get(f"/api/books/{b1.id}/cover").status_code == 200
    assert (
        client.patch(f"/api/books/{b2.id}", json={"title": "Renamed EPUB"}).json()["title"]
        == "Renamed EPUB"
    )

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from lxml import etree
from pydantic import BaseModel

from bookmgr.core import LibraryService
from bookmgr.models import Book, ReadStatus


class BookPatch(BaseModel):
    title: str | None = None
    authors: list[str] | None = None
    tags: list[str] | None = None
    description: str | None = None
    read_status: ReadStatus | None = None
    rating: int | None = None


class ProgressUpdate(BaseModel):
    progress: str


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>BookMgr Library</title>
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen">
  <header class="sticky top-0 z-20 bg-slate-950/90 backdrop-blur border-b border-slate-800 px-6 py-4 flex flex-wrap gap-3 items-center justify-between">
    <div class="flex items-center gap-4">
      <h1 class="text-xl font-bold tracking-tight">BookMgr</h1>
      <span id="count" class="text-xs text-slate-400"></span>
    </div>
    <div class="flex flex-wrap gap-2 items-center">
      <input id="q" type="search" placeholder="Search title, author, tag..."
             class="bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 w-64 text-sm focus:outline-none focus:border-indigo-500"/>
      <select id="fmtFilter" class="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-sm">
        <option value="">All Formats</option>
        <option value="epub">EPUB</option>
        <option value="pdf">PDF</option>
      </select>
      <select id="statusFilter" class="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-sm">
        <option value="">All Status</option>
        <option value="unread">Unread</option>
        <option value="reading">Reading</option>
        <option value="finished">Finished</option>
      </select>
      <label class="bg-indigo-600 hover:bg-indigo-500 cursor-pointer text-sm font-medium px-3 py-1.5 rounded-lg">
        + Upload
        <input id="upload" type="file" accept=".epub,.pdf" multiple class="hidden"/>
      </label>
    </div>
  </header>

  <main class="p-6 max-w-7xl mx-auto">
    <div id="grid" class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 lg:grid-cols-6 gap-5"></div>
  </main>

  <!-- Book Detail & Edit Modal -->
  <div id="modal" class="fixed inset-0 z-30 hidden bg-black/75 flex items-center justify-center p-4">
    <div class="bg-slate-900 border border-slate-700 rounded-2xl max-w-2xl w-full p-6 max-h-[90vh] overflow-y-auto space-y-4">
      <div class="flex justify-between items-start gap-4">
        <h2 class="text-lg font-bold" id="mTitleHeader">Edit Book</h2>
        <button onclick="closeModal()" class="text-slate-400 hover:text-white text-xl leading-none">&times;</button>
      </div>
      <div class="grid sm:grid-cols-2 gap-3 text-sm">
        <label class="block">Title
          <input id="mTitle" class="mt-1 w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5"/>
        </label>
        <label class="block">Authors (comma-separated)
          <input id="mAuthors" class="mt-1 w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5"/>
        </label>
        <label class="block">Tags (comma-separated)
          <input id="mTags" class="mt-1 w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5"/>
        </label>
        <div class="grid grid-cols-2 gap-2">
          <label class="block">Status
            <select id="mStatus" class="mt-1 w-full bg-slate-950 border border-slate-700 rounded-lg px-2 py-1.5">
              <option value="unread">Unread</option>
              <option value="reading">Reading</option>
              <option value="finished">Finished</option>
            </select>
          </label>
          <label class="block">Rating (1-5)
            <input id="mRating" type="number" min="1" max="5" class="mt-1 w-full bg-slate-950 border border-slate-700 rounded-lg px-2 py-1.5"/>
          </label>
        </div>
      </div>
      <label class="block text-sm">Description
        <textarea id="mDesc" rows="3" class="mt-1 w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5"></textarea>
      </label>
      <div id="mFormats" class="flex flex-wrap gap-2"></div>
      <div class="flex justify-between pt-2 border-t border-slate-800">
        <button onclick="deleteCurrent()" class="text-xs px-3 py-1.5 rounded-lg bg-red-950 text-red-300 hover:bg-red-900">Delete Book</button>
        <div class="flex gap-2">
          <button onclick="closeModal()" class="text-sm px-3 py-1.5 rounded-lg bg-slate-800">Cancel</button>
          <button onclick="saveCurrent()" class="text-sm px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 font-medium">Save</button>
        </div>
      </div>
    </div>
  </div>

  <script>
    const grid = document.getElementById('grid');
    const q = document.getElementById('q');
    const fmtFilter = document.getElementById('fmtFilter');
    const statusFilter = document.getElementById('statusFilter');
    let booksCache = [];
    let currentId = null;

    async function load() {
      const params = new URLSearchParams();
      if (q.value.trim()) params.set('q', q.value.trim());
      if (fmtFilter.value) params.set('fmt', fmtFilter.value);
      if (statusFilter.value) params.set('status', statusFilter.value);
      const books = await (await fetch(`/api/books?${params}`)).json();
      booksCache = books;
      document.getElementById('count').textContent = `${books.length} books`;
      grid.innerHTML = books.map(b => `
        <div class="bg-slate-900 border border-slate-800 hover:border-slate-600 rounded-xl overflow-hidden flex flex-col transition">
          <div onclick="openModal('${b.id}')" class="cursor-pointer aspect-[2/3] bg-slate-800 flex items-center justify-center overflow-hidden relative">
            ${b.has_cover
              ? `<img src="/api/books/${b.id}/cover" class="w-full h-full object-cover" loading="lazy"/>`
              : `<span class="text-xs text-slate-400 p-3 text-center">${b.title}</span>`}
            <span class="absolute top-2 right-2 text-[10px] px-1.5 py-0.5 rounded bg-black/70 uppercase">${b.read_status}</span>
          </div>
          <div class="p-3 flex-1 flex flex-col justify-between gap-2">
            <div onclick="openModal('${b.id}')" class="cursor-pointer">
              <h2 class="text-sm font-semibold line-clamp-2">${b.title}</h2>
              <p class="text-xs text-slate-400 truncate">${b.authors.join(', ')}</p>
            </div>
            <div class="flex flex-wrap gap-1.5">
              ${b.formats.map(f => `
                <a href="/read/${b.id}/${f.format}" class="text-[11px] px-2 py-0.5 rounded bg-indigo-600/80 hover:bg-indigo-500 uppercase">Read ${f.format}</a>
                <a href="/api/books/${b.id}/download/${f.format}" class="text-[11px] px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700" title="Download">&darr;</a>
              `).join('')}
            </div>
          </div>
        </div>
      `).join('');
    }

    function openModal(id) {
      const b = booksCache.find(x => x.id === id);
      if (!b) return;
      currentId = id;
      document.getElementById('mTitleHeader').textContent = b.title;
      document.getElementById('mTitle').value = b.title;
      document.getElementById('mAuthors').value = b.authors.join(', ');
      document.getElementById('mTags').value = b.tags.join(', ');
      document.getElementById('mStatus').value = b.read_status;
      document.getElementById('mRating').value = b.rating || '';
      document.getElementById('mDesc').value = b.description || '';
      document.getElementById('mFormats').innerHTML = b.formats.map(f =>
        `<a href="/read/${b.id}/${f.format}" class="text-xs px-3 py-1 rounded bg-indigo-600 hover:bg-indigo-500">Read ${f.format.toUpperCase()}</a>
         <a href="/api/books/${b.id}/download/${f.format}" class="text-xs px-3 py-1 rounded bg-slate-800 hover:bg-slate-700">Download ${f.format.toUpperCase()} (${Math.round(f.file_size/1024)} KB)</a>`
      ).join('');
      document.getElementById('modal').classList.remove('hidden');
    }

    function closeModal() {
      document.getElementById('modal').classList.add('hidden');
      currentId = null;
    }

    async function saveCurrent() {
      if (!currentId) return;
      const ratingVal = document.getElementById('mRating').value;
      const payload = {
        title: document.getElementById('mTitle').value,
        authors: document.getElementById('mAuthors').value.split(',').map(s => s.trim()).filter(Boolean),
        tags: document.getElementById('mTags').value.split(',').map(s => s.trim()).filter(Boolean),
        read_status: document.getElementById('mStatus').value,
        rating: ratingVal ? parseInt(ratingVal, 10) : null,
        description: document.getElementById('mDesc').value,
      };
      await fetch(`/api/books/${currentId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      closeModal();
      load();
    }

    async function deleteCurrent() {
      if (!currentId || !confirm('Delete this book and its files from disk?')) return;
      await fetch(`/api/books/${currentId}?delete_files=true`, { method: 'DELETE' });
      closeModal();
      load();
    }

    let timer;
    q.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 200); });
    fmtFilter.addEventListener('change', load);
    statusFilter.addEventListener('change', load);
    document.getElementById('upload').addEventListener('change', async (e) => {
      for (const file of e.target.files) {
        const fd = new FormData();
        fd.append('file', file);
        await fetch('/api/books', { method: 'POST', body: fd });
      }
      e.target.value = '';
      load();
    });
    load();
  </script>
</body>
</html>
"""


def _reader_html(book: Book, fmt: str) -> str:
    file_url = f"/api/books/{book.id}/download/{fmt}?inline=1"
    if fmt == "pdf":
        return f"""<!doctype html><html><head><meta charset="utf-8"/><title>{book.title}</title>
        <style>html,body,iframe{{margin:0;height:100%;width:100%;border:0;background:#111;}}</style></head>
        <body><iframe src="{file_url}"></iframe></body></html>"""

    saved_cfi = book.reading_progress or ""
    return f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>{book.title}</title>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/jszip/3.10.1/jszip.min.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/epubjs/dist/epub.min.js"></script>
  <style>
    body {{ margin:0; font-family:system-ui; background:#0f172a; color:#e2e8f0; display:flex; flex-direction:column; height:100vh; }}
    header {{ padding:8px 16px; background:#020617; border-bottom:1px solid #1e293b; display:flex; justify-content:space-between; align-items:center; gap:12px; }}
    #viewer {{ flex:1; background:#fff; color:#111; overflow:hidden; }}
    button, a {{ background:#1e293b; color:#e2e8f0; border:0; padding:6px 12px; border-radius:6px; cursor:pointer; text-decoration:none; font-size:13px; }}
  </style>
</head>
<body>
  <header>
    <a href="/">&larr; Library</a>
    <strong>{book.title}</strong>
    <div style="display:flex;gap:8px;">
      <button onclick="rendition.prev()">Prev</button>
      <button onclick="rendition.next()">Next</button>
    </div>
  </header>
  <div id="viewer"></div>
  <script>
    const book = ePub("{file_url}", {{ openAs: "epub" }});
    const rendition = book.renderTo("viewer", {{ width: "100%", height: "100%" }});
    const saved = {saved_cfi!r};
    rendition.display(saved || undefined);
    rendition.on("relocated", (loc) => {{
      if (loc && loc.start && loc.start.cfi) {{
        fetch("/api/books/{book.id}/progress", {{
          method: "PUT",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ progress: loc.start.cfi }})
        }});
      }}
    }});
    document.addEventListener("keyup", (e) => {{
      if (e.key === "ArrowLeft") rendition.prev();
      if (e.key === "ArrowRight") rendition.next();
    }});
  </script>
</body>
</html>"""


def create_app(svc: LibraryService) -> FastAPI:
    app = FastAPI(title="BookMgr")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return INDEX_HTML

    @app.get("/read/{book_id}/{fmt}", response_class=HTMLResponse)
    def reader(book_id: str, fmt: str) -> str:
        try:
            book = svc.get_book(book_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Book not found")
        if fmt.lower() not in {f.format for f in book.formats}:
            raise HTTPException(status_code=404, detail="Format not found")
        return _reader_html(book, fmt.lower())

    @app.get("/api/books", response_model=list[Book])
    def api_list_books(
        q: str | None = Query(None),
        fmt: str | None = Query(None),
        status: ReadStatus | None = Query(None),
    ) -> list[Book]:
        books = svc.search_books(q) if q else svc.list_books(fmt=fmt, status=status)
        if q:
            if fmt:
                books = [b for b in books if any(f.format == fmt.lower() for f in b.formats)]
            if status:
                books = [b for b in books if b.read_status == status]
        return books

    @app.get("/api/books/{book_id}", response_model=Book)
    def api_get_book(book_id: str) -> Book:
        try:
            return svc.get_book(book_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Book not found")

    @app.patch("/api/books/{book_id}", response_model=Book)
    def api_patch_book(book_id: str, patch: BookPatch) -> Book:
        try:
            return svc.update_book(
                book_id,
                title=patch.title,
                authors=patch.authors,
                tags=patch.tags,
                description=patch.description,
                status=patch.read_status,
                rating=patch.rating,
            )
        except KeyError:
            raise HTTPException(status_code=404, detail="Book not found")

    @app.delete("/api/books/{book_id}")
    def api_delete_book(book_id: str, delete_files: bool = False) -> dict[str, str]:
        try:
            deleted = svc.delete_book(book_id, delete_files=delete_files)
            return {"deleted": deleted.id}
        except KeyError:
            raise HTTPException(status_code=404, detail="Book not found")

    @app.put("/api/books/{book_id}/progress", response_model=Book)
    def api_progress(book_id: str, body: ProgressUpdate) -> Book:
        try:
            return svc.save_progress(book_id, body.progress)
        except KeyError:
            raise HTTPException(status_code=404, detail="Book not found")

    @app.get("/api/books/{book_id}/cover")
    def api_cover(book_id: str) -> FileResponse:
        cover = svc.config.covers_dir / f"{book_id}.webp"
        if not cover.exists():
            raise HTTPException(status_code=404, detail="Cover not found")
        return FileResponse(cover, media_type="image/webp")

    @app.get("/api/books/{book_id}/download/{fmt}")
    def api_download(book_id: str, fmt: str, inline: bool = False) -> FileResponse:
        try:
            book = svc.get_book(book_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Book not found")
        for f in book.formats:
            if f.format == fmt.lower():
                file_path = svc.config.library_path / f.file_path
                if file_path.exists():
                    media = "application/pdf" if f.format == "pdf" else "application/epub+zip"
                    headers = (
                        {"Content-Disposition": f'inline; filename="{book.title}.{f.format}"'}
                        if inline
                        else None
                    )
                    return FileResponse(
                        file_path,
                        media_type=media,
                        filename=None if inline else f"{book.title}.{f.format}",
                        headers=headers,
                    )
        raise HTTPException(status_code=404, detail="Format not found")

    @app.post("/api/books", response_model=Book)
    async def api_upload(file: UploadFile = File(...)) -> Book:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in {".epub", ".pdf"}:
            raise HTTPException(status_code=400, detail="Only .epub and .pdf supported")
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = Path(tmp.name)
        try:
            book, _ = svc.add_file(tmp_path)
            return book
        finally:
            tmp_path.unlink(missing_ok=True)

    @app.get("/opds/opensearch.xml")
    def opds_opensearch(request: Request) -> Response:
        base = str(request.base_url).rstrip("/")
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<OpenSearchDescription xmlns="http://a9.com/-/spec/opensearch/1.1/">'
            "<ShortName>BookMgr</ShortName>"
            "<Description>Search BookMgr Library</Description>"
            f'<Url type="application/atom+xml;profile=opds-catalog;kind=acquisition" '
            f'template="{base}/opds?q={{searchTerms}}"/>'
            "</OpenSearchDescription>"
        )
        return Response(content=xml, media_type="application/opensearchdescription+xml")

    @app.get("/opds")
    def opds_catalog(request: Request, q: str | None = Query(None)) -> Response:
        base = str(request.base_url).rstrip("/")
        books = svc.search_books(q) if q else svc.list_books(limit=500)

        atom_ns = "http://www.w3.org/2005/Atom"
        feed = etree.Element(f"{{{atom_ns}}}feed", nsmap={None: atom_ns})
        etree.SubElement(feed, "id").text = f"{base}/opds"
        etree.SubElement(feed, "title").text = f"BookMgr: {q}" if q else "BookMgr Library"

        etree.SubElement(
            feed,
            "link",
            rel="self",
            href=f"{base}/opds",
            type="application/atom+xml;profile=opds-catalog;kind=acquisition",
        )
        etree.SubElement(
            feed,
            "link",
            rel="search",
            href=f"{base}/opds/opensearch.xml",
            type="application/opensearchdescription+xml",
        )

        for b in books:
            entry = etree.SubElement(feed, "entry")
            etree.SubElement(entry, "id").text = f"urn:uuid:{b.id}"
            etree.SubElement(entry, "title").text = b.title
            etree.SubElement(entry, "updated").text = b.updated_at.isoformat()
            for author_name in b.authors:
                author_el = etree.SubElement(entry, "author")
                etree.SubElement(author_el, "name").text = author_name
            if b.description:
                summary = etree.SubElement(entry, "summary", type="text")
                summary.text = b.description
            if b.has_cover:
                etree.SubElement(
                    entry,
                    "link",
                    rel="http://opds-spec.org/image/thumbnail",
                    href=f"{base}/api/books/{b.id}/cover",
                    type="image/webp",
                )
            for fmt in b.formats:
                mime = "application/pdf" if fmt.format == "pdf" else "application/epub+zip"
                etree.SubElement(
                    entry,
                    "link",
                    rel="http://opds-spec.org/acquisition",
                    href=f"{base}/api/books/{b.id}/download/{fmt.format}",
                    type=mime,
                )

        xml_bytes = etree.tostring(feed, xml_declaration=True, encoding="utf-8")
        return Response(
            content=xml_bytes,
            media_type="application/atom+xml;profile=opds-catalog;kind=acquisition;charset=utf-8",
        )

    return app


def create_default_app() -> FastAPI:
    from bookmgr.config import Config

    cfg = Config.load()
    svc = LibraryService(cfg)
    svc.ensure_initialized()
    return create_app(svc)

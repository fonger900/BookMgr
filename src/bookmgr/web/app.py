from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

from bookmgr.core import LibraryService
from bookmgr.models import Book

HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>BookMgr Library</title>
  <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen">
  <header class="border-b border-slate-800 px-6 py-4 flex flex-wrap gap-4 items-center justify-between">
    <h1 class="text-xl font-bold tracking-tight">BookMgr</h1>
    <input id="q" type="search" placeholder="Search title, author, tag..."
           class="bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 w-72 text-sm focus:outline-none focus:border-indigo-500"/>
    <label class="bg-indigo-600 hover:bg-indigo-500 cursor-pointer text-sm font-medium px-3 py-1.5 rounded-lg">
      Upload EPUB/PDF
      <input id="upload" type="file" accept=".epub,.pdf" multiple class="hidden"/>
    </label>
  </header>
  <main class="p-6 max-w-7xl mx-auto">
    <div id="grid" class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 lg:grid-cols-6 gap-5"></div>
  </main>
  <script>
    const grid = document.getElementById('grid');
    const q = document.getElementById('q');

    async function load(query = '') {
      const url = query ? `/api/books?q=${encodeURIComponent(query)}` : '/api/books';
      const books = await (await fetch(url)).json();
      grid.innerHTML = books.map(b => `
        <div class="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden flex flex-col">
          <div class="aspect-[2/3] bg-slate-800 flex items-center justify-center overflow-hidden">
            ${b.has_cover
              ? `<img src="/api/books/${b.id}/cover" class="w-full h-full object-cover" loading="lazy"/>`
              : `<span class="text-xs text-slate-400 p-3 text-center">${b.title}</span>`}
          </div>
          <div class="p-3 flex-1 flex flex-col justify-between gap-2">
            <div>
              <h2 class="text-sm font-semibold line-clamp-2">${b.title}</h2>
              <p class="text-xs text-slate-400 truncate">${b.authors.join(', ')}</p>
            </div>
            <div class="flex flex-wrap gap-1.5">
              ${b.formats.map(f => `<a href="/api/books/${b.id}/download/${f.format}"
                class="text-[11px] px-2 py-0.5 rounded bg-slate-800 hover:bg-indigo-600 uppercase">${f.format}</a>`).join('')}
            </div>
          </div>
        </div>
      `).join('');
    }

    let timer;
    q.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => load(q.value.trim()), 200);
    });

    document.getElementById('upload').addEventListener('change', async (e) => {
      for (const file of e.target.files) {
        const fd = new FormData();
        fd.append('file', file);
        await fetch('/api/books', { method: 'POST', body: fd });
      }
      e.target.value = '';
      load(q.value.trim());
    });

    load();
  </script>
</body>
</html>
"""


def create_app(svc: LibraryService) -> FastAPI:
    app = FastAPI(title="BookMgr")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return HTML_PAGE

    @app.get("/api/books", response_model=list[Book])
    def api_list_books(q: str | None = Query(None)) -> list[Book]:
        if q:
            return svc.search_books(q)
        return svc.list_books()

    @app.get("/api/books/{book_id}", response_model=Book)
    def api_get_book(book_id: str) -> Book:
        try:
            return svc.get_book(book_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Book not found")

    @app.get("/api/books/{book_id}/cover")
    def api_cover(book_id: str) -> FileResponse:
        cover = svc.config.covers_dir / f"{book_id}.webp"
        if not cover.exists():
            raise HTTPException(status_code=404, detail="Cover not found")
        return FileResponse(cover, media_type="image/webp")

    @app.get("/api/books/{book_id}/download/{fmt}")
    def api_download(book_id: str, fmt: str) -> FileResponse:
        try:
            book = svc.get_book(book_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Book not found")
        for f in book.formats:
            if f.format == fmt.lower():
                file_path = svc.config.library_path / f.file_path
                if file_path.exists():
                    return FileResponse(file_path, filename=f"{book.title}.{f.format}")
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

    return app

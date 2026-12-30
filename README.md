# BookMgr

[![CI](https://github.com/fonger900/BookMgr/actions/workflows/ci.yml/badge.svg)](https://github.com/fonger900/BookMgr/actions/workflows/ci.yml)

A local-first CLI ebook library manager for **EPUB** and **PDF** files with an integrated **Web UI** and **in-browser reader**.

## Features

- **CLI & Web UI over a shared core:** Manage your library from the terminal or browser with a single SQLite (WAL + FTS5) index.
- **Automatic metadata & cover extraction:**
  - **EPUB:** Parses OPF/Dublin Core metadata and embedded cover art.
  - **PDF:** Extracts PDF metadata, page counts, and renders page 1 as a WebP cover thumbnail via PyMuPDF.
- **SHA-256 deduplication:** Prevents duplicate imports regardless of filename, while supporting multiple formats (`EPUB` + `PDF`) under one book record.
- **Instant full-text search:** Powered by SQLite FTS5 across titles, authors, tags, and descriptions.
- **Built-in Web Reader:** Read EPUBs (`epub.js`) with saved reading progress (CFI) and PDFs directly in the browser.
- **Scriptable CLI:** Supports `--json` output on `list`, `search`, and `show` for piping to tools like `jq` or `fzf`.

---

## Installation

Requires **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/).

```bash
# Clone / enter project directory
cd bookmgr

# Install dependencies (including dev tools)
uv sync --extra dev

# Optional: install `books` globally on your PATH
uv tool install .
```

---

## Quick Start

```bash
# 1. Initialize a library (defaults to ~/BooksLibrary)
books init

# 2. Import ebooks (files or directories recursively)
books add ~/Downloads/ebooks/

# 3. List and search books
books list
books search "lovelace"

# 4. Start the web interface at http://127.0.0.1:8080
books serve
```

_(If you haven't installed globally with `uv tool install .`, prefix commands with `uv run`, e.g. `uv run books serve`.)_

---

## CLI Reference

Global options supported across library commands:

- `--library, -l PATH` — Override the configured library directory (or set `BOOKMGR_LIBRARY`).

### Commands

| Command                | Description                                         | Example                                    |
| :--------------------- | :-------------------------------------------------- | :----------------------------------------- |
| `books init [PATH]`    | Initialize a new library & config                   | `books init ~/BooksLibrary`                |
| `books add <PATH...>`  | Import EPUB/PDF files or directories                | `books add ./inbox --move -t scifi`        |
| `books list`           | List books with optional filters                    | `books list -f epub -s reading --json`     |
| `books search <QUERY>` | Full-text search via FTS5                           | `books search "compilers" --json`          |
| `books show <ID>`      | Show full metadata & file paths                     | `books show a1b2c3d4`                      |
| `books edit <ID>`      | Update title, authors, tags, status, rating         | `books edit a1b2c3d4 -s finished -r 5`     |
| `books rm <ID>`        | Remove book from DB (add `--delete-files` for disk) | `books rm a1b2c3d4 --delete-files`         |
| `books check`          | Verify files on disk and SHA-256 hashes             | `books check`                              |
| `books serve`          | Launch the FastAPI web UI & API server              | `books serve --host 127.0.0.1 --port 8080` |

> **Tip:** Book IDs support short prefix matching (e.g., the first 8 characters shown in `books list`).

---

## Web Interface & API

Start the server with `books serve` and open **http://127.0.0.1:8080**.

### Web UI Capabilities

- Cover grid view with live search, format filter (`EPUB`/`PDF`), and read status filter
- Drag-and-drop / file-picker upload
- Book detail modal for editing metadata, tags, status, rating, and deleting books
- Integrated EPUB (`epub.js`) and PDF browser reader with automatic progress saving

### REST API Endpoints

| Method   | Endpoint                              | Description                                         |
| :------- | :------------------------------------ | :-------------------------------------------------- |
| `GET`    | `/`                                   | Library Web UI                                      |
| `GET`    | `/read/{book_id}/{fmt}`               | In-browser EPUB/PDF reader                          |
| `GET`    | `/api/books`                          | List or search (`?q=...&fmt=...&status=...`)        |
| `POST`   | `/api/books`                          | Upload an `.epub` or `.pdf` (`multipart/form-data`) |
| `GET`    | `/api/books/{book_id}`                | Get book metadata                                   |
| `PATCH`  | `/api/books/{book_id}`                | Update metadata, status, rating, or tags            |
| `DELETE` | `/api/books/{book_id}`                | Delete book (`?delete_files=true` optional)         |
| `GET`    | `/api/books/{book_id}/cover`          | Fetch cached WebP cover thumbnail                   |
| `GET`    | `/api/books/{book_id}/download/{fmt}` | Download (or `?inline=1` stream) book file          |
| `PUT`    | `/api/books/{book_id}/progress`       | Save reading progress (`{"progress": "..."}`)       |

---

## Configuration & Storage Layout

Configuration is stored at `~/.config/bookmgr/config.toml` (override with `BOOKMGR_CONFIG` or `XDG_CONFIG_HOME`):

```toml
library_path = "/home/user/BooksLibrary"
host = "127.0.0.1"
port = 8080
```

Library directory structure:

```text
~/BooksLibrary/
├── .library.db                  # SQLite database (WAL mode + FTS5)
├── .covers/                     # Cached 360px WebP thumbnails (<uuid>.webp)
└── books/
    └── <Author>/
        └── <Title> [<short_id>]/
            ├── book.epub
            └── book.pdf
```

---

## Development & Testing

```bash
# Run test suite
uv run pytest

# Lint with ruff
uv run ruff check src tests
```

## Production Notes

- **Reverse Proxy / Auth:** `books serve` has no built-in authentication. Keep it bound to `127.0.0.1` behind **Tailscale**, **Caddy**, or **Nginx** (set `client_max_body_size 500M;` in Nginx for large PDFs).
- **Single Worker:** Run Uvicorn with 1 worker (default) to avoid SQLite write-lock contention.
- **Backups:** Back up `.library.db` safely while running using SQLite's online backup command:
  ```bash
  sqlite3 ~/BooksLibrary/.library.db ".backup /backups/library.db"
  ```

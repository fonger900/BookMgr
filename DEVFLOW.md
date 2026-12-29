Here is a clean day-to-day development workflow for `bookmgr` that keeps your real ebook library safe and gives you instant auto-reload while coding.

---

### 1. Keep a Separate Dev Library
Never test code changes against your real `~/BooksLibrary`. Point your shell session to a disposable folder using `BOOKMGR_LIBRARY`:

```bash
export BOOKMGR_LIBRARY=/tmp/bookmgr-dev
uv run books init
uv run books add /path/to/a/few/sample/books/
```

Now every `uv run books ...` command and the dev web server will only touch `/tmp/bookmgr-dev`.

---

### 2. Enable Auto-Reload for Web UI / API Development

Uvicorn's `--reload` requires a module import string rather than a pre-built app object. Add this 4-line factory function at the bottom of `src/bookmgr/web/app.py`:

```python
def create_default_app() -> FastAPI:
    from bookmgr.config import Config

    cfg = Config.load()
    svc = LibraryService(cfg)
    svc.ensure_initialized()
    return create_app(svc)
```

Now start the dev server with hot-reload:

```bash
BOOKMGR_LIBRARY=/tmp/bookmgr-dev uv run uvicorn bookmgr.web.app:create_default_app --factory --reload --port 8080
```

Whenever you edit Python, HTML, or API routes in `src/`, Uvicorn restarts in under a second.

---

### 3. Fast CLI & Test Iteration Loop

Because `uv sync` installs your package in editable mode (`-e`), edits in `src/bookmgr/` take effect immediately:

```bash
# Test CLI changes directly
uv run books list
uv run books search "dune" --json

# Run tests (fast, uses pytest tmp_path so it never touches real files)
uv run pytest -v

# Lint & auto-format before committing
uv run ruff check --fix src tests
uv run ruff format src tests
```

*(Tip: add `uv run pytest -k test_name` to run a single test while building new features like `/opds`.)*

---

### 4. Recommended Git / Feature Loop

1. **Write or update a test** in `tests/test_core.py` (or `tests/test_opds.py`, etc.).
2. **Implement** the change in `src/bookmgr/`.
3. **Verify** with:
   ```bash
   uv run ruff check src tests && uv run pytest
   ```
4. **Manual smoke test** against `/tmp/bookmgr-dev` (CLI + browser / KOReader).
5. **Commit** your changes (`git add -p && git commit`).

---

### 5. Ship Your Changes to Your Local/Prod Install

Once your branch is passing tests, update the global `books` command and restart your service (if using `systemd`):

```bash
uv tool install --reinstall .
systemctl --user restart bookmgr   # only if running systemd service
```

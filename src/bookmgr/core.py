from __future__ import annotations

import hashlib
import io
import re
import shutil
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image

from bookmgr import db
from bookmgr.config import Config
from bookmgr.extractors import extract_metadata
from bookmgr.models import Book, BookFormat, ReadStatus

SUPPORTED_EXTS = {".epub", ".pdf"}


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _safe_filename(value: str, fallback: str = "Unknown", max_len: int = 80) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", value).strip(" .")
    return (cleaned[:max_len].strip(" .")) or fallback


def _sort_title(title: str) -> str:
    lowered = title.strip().lower()
    for prefix in ("the ", "a ", "an "):
        if lowered.startswith(prefix):
            return title[len(prefix) :].strip()
    return title.strip()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _save_cover(cover_bytes: bytes, dest: Path) -> bool:
    try:
        with Image.open(io.BytesIO(cover_bytes)) as img:
            img = img.convert("RGB")
            img.thumbnail((360, 540), Image.Resampling.LANCZOS)
            dest.parent.mkdir(parents=True, exist_ok=True)
            img.save(dest, format="WEBP", quality=82)
        return True
    except (OSError, ValueError):
        return False


class LibraryService:
    def __init__(self, config: Config) -> None:
        self.config = config

    def init_library(self) -> None:
        self.config.library_path.mkdir(parents=True, exist_ok=True)
        self.config.covers_dir.mkdir(parents=True, exist_ok=True)
        self.config.books_dir.mkdir(parents=True, exist_ok=True)
        db.init_db(self.config.db_path)
        self.config.save()

    def ensure_initialized(self) -> None:
        if not self.config.db_path.exists():
            self.init_library()

    def _hydrate_book(self, conn: sqlite3.Connection, row: sqlite3.Row) -> Book:
        book_id = row["id"]
        authors = [
            r["name"]
            for r in conn.execute(
                "SELECT a.name FROM authors a JOIN book_authors ba ON a.id = ba.author_id WHERE ba.book_id = ?",
                (book_id,),
            )
        ]
        tags = [
            r["name"]
            for r in conn.execute(
                "SELECT t.name FROM tags t JOIN book_tags bt ON t.id = bt.tag_id WHERE bt.book_id = ?",
                (book_id,),
            )
        ]
        formats = [
            BookFormat(**dict(r))
            for r in conn.execute(
                "SELECT id, book_id, format, file_path, file_size, sha256, page_count FROM formats WHERE book_id = ?",
                (book_id,),
            )
        ]
        return Book(
            id=book_id,
            title=row["title"],
            sort_title=row["sort_title"],
            authors=authors,
            tags=tags,
            description=row["description"],
            publisher=row["publisher"],
            published_date=row["published_date"],
            language=row["language"],
            isbn=row["isbn"],
            rating=row["rating"],
            read_status=ReadStatus(row["read_status"]),
            formats=formats,
            has_cover=bool(row["has_cover"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            reading_progress=row["reading_progress"],
        )

    def add_file(
        self,
        src_path: Path,
        move: bool = False,
        extra_tags: list[str] | None = None,
        book_id: str | None = None,
    ) -> tuple[Book, bool]:
        """Returns (Book, created_new). Raises ValueError on invalid/duplicate."""
        self.ensure_initialized()
        src_path = src_path.expanduser().resolve()
        ext = src_path.suffix.lower()
        if ext not in SUPPORTED_EXTS:
            raise ValueError(f"Unsupported extension: {ext}")
        if not src_path.is_file():
            raise FileNotFoundError(src_path)

        file_hash = _sha256_file(src_path)
        file_size = src_path.stat().st_size
        fmt_name = ext.lstrip(".")

        with db.get_conn(self.config.db_path) as conn:
            existing_fmt = conn.execute(
                "SELECT book_id FROM formats WHERE sha256 = ?", (file_hash,)
            ).fetchone()
            if existing_fmt:
                row = conn.execute(
                    "SELECT * FROM books WHERE id = ?", (existing_fmt["book_id"],)
                ).fetchone()
                return self._hydrate_book(conn, row), False

            meta = extract_metadata(src_path)
            now = _now_iso()

            if book_id:
                book = self.get_book(book_id)
                target_book_id = book.id
                author_folder = _safe_filename(
                    book.authors[0] if book.authors else "Unknown Author"
                )
                title_folder = f"{_safe_filename(book.title)} [{target_book_id[:8]}]"
                created_new = False
            else:
                target_book_id = str(uuid.uuid4())
                author_folder = _safe_filename(
                    meta.authors[0] if meta.authors else "Unknown Author"
                )
                title_folder = f"{_safe_filename(meta.title)} [{target_book_id[:8]}]"
                has_cover = False
                if meta.cover_bytes:
                    has_cover = _save_cover(
                        meta.cover_bytes, self.config.covers_dir / f"{target_book_id}.webp"
                    )

                conn.execute(
                    """
                    INSERT INTO books (
                        id, title, sort_title, description, publisher, published_date,
                        language, isbn, read_status, has_cover, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        target_book_id,
                        meta.title,
                        _sort_title(meta.title),
                        meta.description,
                        meta.publisher,
                        meta.published_date,
                        meta.language,
                        meta.isbn,
                        ReadStatus.UNREAD.value,
                        int(has_cover),
                        now,
                        now,
                    ),
                )
                for author in meta.authors or ["Unknown Author"]:
                    conn.execute("INSERT OR IGNORE INTO authors (name) VALUES (?)", (author,))
                    aid = conn.execute(
                        "SELECT id FROM authors WHERE name = ?", (author,)
                    ).fetchone()["id"]
                    conn.execute(
                        "INSERT OR IGNORE INTO book_authors (book_id, author_id) VALUES (?, ?)",
                        (target_book_id, aid),
                    )

                all_tags = set(meta.tags) | set(extra_tags or [])
                for tag in all_tags:
                    t = tag.strip()
                    if not t:
                        continue
                    conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (t,))
                    tid = conn.execute("SELECT id FROM tags WHERE name = ?", (t,)).fetchone()["id"]
                    conn.execute(
                        "INSERT OR IGNORE INTO book_tags (book_id, tag_id) VALUES (?, ?)",
                        (target_book_id, tid),
                    )

                created_new = True

            dest_dir = self.config.books_dir / author_folder / title_folder
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest_file = dest_dir / f"book.{fmt_name}"
            if dest_file.exists():
                dest_file = dest_dir / f"book_{uuid.uuid4().hex[:6]}.{fmt_name}"

            if move:
                shutil.move(str(src_path), str(dest_file))
            else:
                shutil.copy2(str(src_path), str(dest_file))

            rel_path = dest_file.relative_to(self.config.library_path).as_posix()
            conn.execute(
                """
                INSERT INTO formats (id, book_id, format, file_path, file_size, sha256, page_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    target_book_id,
                    fmt_name,
                    rel_path,
                    file_size,
                    file_hash,
                    meta.page_count,
                    now,
                ),
            )
            db.sync_fts(conn, target_book_id)
            row = conn.execute("SELECT * FROM books WHERE id = ?", (target_book_id,)).fetchone()
            return self._hydrate_book(conn, row), created_new

    def get_book(self, id_or_prefix: str) -> Book:
        self.ensure_initialized()
        with db.get_conn(self.config.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM books WHERE id = ? OR id LIKE ?",
                (id_or_prefix, f"{id_or_prefix}%"),
            ).fetchall()
            if not rows:
                raise KeyError(f"Book not found: {id_or_prefix}")
            if len(rows) > 1:
                raise ValueError(f"Ambiguous ID prefix '{id_or_prefix}' matches {len(rows)} books")
            return self._hydrate_book(conn, rows[0])

    def list_books(
        self,
        author: str | None = None,
        tag: str | None = None,
        fmt: str | None = None,
        status: ReadStatus | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Book]:
        self.ensure_initialized()
        clauses: list[str] = []
        params: list[object] = []

        if author:
            clauses.append(
                "EXISTS (SELECT 1 FROM book_authors ba JOIN authors a ON a.id = ba.author_id WHERE ba.book_id = b.id AND LOWER(a.name) LIKE ?)"
            )
            params.append(f"%{author.lower()}%")
        if tag:
            clauses.append(
                "EXISTS (SELECT 1 FROM book_tags bt JOIN tags t ON t.id = bt.tag_id WHERE bt.book_id = b.id AND LOWER(t.name) = ?)"
            )
            params.append(tag.lower())
        if fmt:
            clauses.append(
                "EXISTS (SELECT 1 FROM formats f WHERE f.book_id = b.id AND f.format = ?)"
            )
            params.append(fmt.lower())
        if status:
            clauses.append("b.read_status = ?")
            params.append(status.value)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT b.* FROM books b {where_sql} ORDER BY b.sort_title COLLATE NOCASE ASC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with db.get_conn(self.config.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._hydrate_book(conn, r) for r in rows]

    def search_books(self, query: str, limit: int = 50) -> list[Book]:
        self.ensure_initialized()
        tokens = [f'"{tok.replace(chr(34), "")}"' for tok in query.strip().split() if tok]
        if not tokens:
            return self.list_books(limit=limit)
        fts_query = " AND ".join(tokens)

        with db.get_conn(self.config.db_path) as conn:
            rows = conn.execute(
                """
                SELECT b.* FROM books b
                JOIN books_fts fts ON b.id = fts.book_id
                WHERE books_fts MATCH ?
                ORDER BY bm25(books_fts)
                LIMIT ?
                """,
                (fts_query, limit),
            ).fetchall()
            return [self._hydrate_book(conn, r) for r in rows]

    def update_book(
        self,
        id_or_prefix: str,
        title: str | None = None,
        authors: list[str] | None = None,
        tags: list[str] | None = None,
        description: str | None = None,
        status: ReadStatus | None = None,
        rating: int | None = None,
    ) -> Book:
        book = self.get_book(id_or_prefix)
        with db.get_conn(self.config.db_path) as conn:
            if title is not None:
                conn.execute(
                    "UPDATE books SET title = ?, sort_title = ?, updated_at = ? WHERE id = ?",
                    (title, _sort_title(title), _now_iso(), book.id),
                )
            if description is not None:
                conn.execute(
                    "UPDATE books SET description = ?, updated_at = ? WHERE id = ?",
                    (description, _now_iso(), book.id),
                )
            if status is not None:
                conn.execute(
                    "UPDATE books SET read_status = ?, updated_at = ? WHERE id = ?",
                    (status.value, _now_iso(), book.id),
                )
            if rating is not None:
                conn.execute(
                    "UPDATE books SET rating = ?, updated_at = ? WHERE id = ?",
                    (rating, _now_iso(), book.id),
                )
            if authors is not None:
                conn.execute("DELETE FROM book_authors WHERE book_id = ?", (book.id,))
                for author in authors:
                    a = author.strip()
                    if not a:
                        continue
                    conn.execute("INSERT OR IGNORE INTO authors (name) VALUES (?)", (a,))
                    aid = conn.execute("SELECT id FROM authors WHERE name = ?", (a,)).fetchone()[
                        "id"
                    ]
                    conn.execute(
                        "INSERT OR IGNORE INTO book_authors (book_id, author_id) VALUES (?, ?)",
                        (book.id, aid),
                    )
            if tags is not None:
                conn.execute("DELETE FROM book_tags WHERE book_id = ?", (book.id,))
                for tag in tags:
                    t = tag.strip()
                    if not t:
                        continue
                    conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (t,))
                    tid = conn.execute("SELECT id FROM tags WHERE name = ?", (t,)).fetchone()["id"]
                    conn.execute(
                        "INSERT OR IGNORE INTO book_tags (book_id, tag_id) VALUES (?, ?)",
                        (book.id, tid),
                    )
            db.sync_fts(conn, book.id)
            row = conn.execute("SELECT * FROM books WHERE id = ?", (book.id,)).fetchone()
            return self._hydrate_book(conn, row)

    def save_progress(self, id_or_prefix: str, progress: str) -> Book:
        book = self.get_book(id_or_prefix)
        new_status = (
            ReadStatus.READING if book.read_status == ReadStatus.UNREAD else book.read_status
        )
        with db.get_conn(self.config.db_path) as conn:
            conn.execute(
                "UPDATE books SET reading_progress = ?, read_status = ?, updated_at = ? WHERE id = ?",
                (progress, new_status.value, _now_iso(), book.id),
            )
            row = conn.execute("SELECT * FROM books WHERE id = ?", (book.id,)).fetchone()
            return self._hydrate_book(conn, row)

    def delete_book(self, id_or_prefix: str, delete_files: bool = False) -> Book:
        book = self.get_book(id_or_prefix)
        with db.get_conn(self.config.db_path) as conn:
            conn.execute("DELETE FROM books WHERE id = ?", (book.id,))
            db.sync_fts(conn, book.id)
        if delete_files:
            cover = self.config.covers_dir / f"{book.id}.webp"
            if cover.exists():
                cover.unlink()
            for fmt in book.formats:
                p = self.config.library_path / fmt.file_path
                if p.exists():
                    p.unlink()
                # Clean empty parent folder
                if p.parent.exists() and not any(p.parent.iterdir()):
                    p.parent.rmdir()
        return book

    def check_integrity(self) -> dict[str, list[str]]:
        self.ensure_initialized()
        missing_files: list[str] = []
        hash_mismatches: list[str] = []
        with db.get_conn(self.config.db_path) as conn:
            for row in conn.execute("SELECT book_id, file_path, sha256 FROM formats"):
                p = self.config.library_path / row["file_path"]
                if not p.exists():
                    missing_files.append(f"{row['book_id'][:8]}: {row['file_path']}")
                elif _sha256_file(p) != row["sha256"]:
                    hash_mismatches.append(f"{row['book_id'][:8]}: {row['file_path']}")
        return {"missing_files": missing_files, "hash_mismatches": hash_mismatches}

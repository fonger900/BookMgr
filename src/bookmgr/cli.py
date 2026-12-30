from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.progress import track
from rich.table import Table

from bookmgr import __version__
from bookmgr.config import Config
from bookmgr.core import SUPPORTED_EXTS, LibraryService
from bookmgr.models import ReadStatus
from bookmgr.web.app import create_app

app = typer.Typer(no_args_is_help=True, help="Local-first CLI ebook library manager.")
console = Console()


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"bookmgr {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show version and exit."
    ),
) -> None:
    pass


def _service(library: Path | None = None) -> LibraryService:
    return LibraryService(Config.load(library_override=library))


@app.command()
def init(path: Path | None = typer.Argument(None, help="Library directory path")) -> None:
    """Initialize a new ebook library."""
    svc = _service(path)
    svc.init_library()
    console.print(f"[green]Initialized library at[/green] {svc.config.library_path}")


@app.command()
def add(
    paths: list[Path] = typer.Argument(..., help="EPUB/PDF files or directories to import"),
    move: bool = typer.Option(False, "--move", help="Move files instead of copying"),
    tag: list[str] = typer.Option([], "--tag", "-t", help="Apply tags on import"),
    book_id: str | None = typer.Option(None, "--book-id", help="Attach format to existing book"),
    library: Path | None = typer.Option(None, "--library", "-l"),
) -> None:
    """Import EPUB/PDF files into the library."""
    svc = _service(library)
    files: list[Path] = []
    for p in paths:
        if p.is_dir():
            files.extend(
                f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in SUPPORTED_EXTS
            )
        elif p.is_file():
            files.append(p)
        else:
            console.print(f"[yellow]Skipping missing path:[/yellow] {p}")

    added, dupes, errors = 0, 0, 0
    for f in track(files, description="Importing..."):
        try:
            _, created = svc.add_file(f, move=move, extra_tags=tag, book_id=book_id)
            if created or book_id:
                added += 1
            else:
                dupes += 1
        except (OSError, ValueError, KeyError, sqlite3.Error) as e:
            errors += 1
            console.print(f"[red]Failed {f.name}:[/red] {e}")

    console.print(
        f"Done: [green]{added} added[/green], [yellow]{dupes} duplicates[/yellow], [red]{errors} errors[/red]"
    )


@app.command("list")
def list_books(
    author: str | None = typer.Option(None, "--author", "-a"),
    tag: str | None = typer.Option(None, "--tag", "-t"),
    fmt: str | None = typer.Option(None, "--format", "-f"),
    status: ReadStatus | None = typer.Option(None, "--status", "-s"),
    as_json: bool = typer.Option(False, "--json", help="Output JSON"),
    library: Path | None = typer.Option(None, "--library", "-l"),
) -> None:
    """List books in the library."""
    svc = _service(library)
    books = svc.list_books(author=author, tag=tag, fmt=fmt, status=status)
    if as_json:
        typer.echo(json.dumps([b.model_dump(mode="json") for b in books], indent=2))
        return

    table = Table(title=f"Library ({len(books)} books)")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Title", style="bold")
    table.add_column("Authors")
    table.add_column("Formats")
    table.add_column("Status")
    table.add_column("Tags")

    for b in books:
        table.add_row(
            b.id[:8],
            b.title,
            ", ".join(b.authors),
            ", ".join(f.format.upper() for f in b.formats),
            b.read_status.value,
            ", ".join(b.tags),
        )
    console.print(table)


@app.command()
def search(
    query: str = typer.Argument(..., help="Full-text search query"),
    as_json: bool = typer.Option(False, "--json"),
    library: Path | None = typer.Option(None, "--library", "-l"),
) -> None:
    """Search books across titles, authors, tags, and descriptions."""
    svc = _service(library)
    books = svc.search_books(query)
    if as_json:
        typer.echo(json.dumps([b.model_dump(mode="json") for b in books], indent=2))
        return
    for b in books:
        fmts = "/".join(f.format.upper() for f in b.formats)
        console.print(
            f"[cyan]{b.id[:8]}[/cyan] [bold]{b.title}[/bold] — {', '.join(b.authors)} [{fmts}]"
        )


@app.command()
def show(
    book_id: str = typer.Argument(...),
    as_json: bool = typer.Option(False, "--json"),
    library: Path | None = typer.Option(None, "--library", "-l"),
) -> None:
    """Show detailed metadata for a book."""
    b = _service(library).get_book(book_id)
    if as_json:
        typer.echo(b.model_dump_json(indent=2))
        return
    console.print(f"[bold]{b.title}[/bold] ({b.id})")
    console.print(f"Authors: {', '.join(b.authors)}")
    console.print(f"Status:  {b.read_status.value}  |  Rating: {b.rating or '-'}")
    console.print(f"Tags:    {', '.join(b.tags) or '-'}")
    for f in b.formats:
        console.print(f"Format:  {f.format.upper()} ({f.file_size // 1024} KB) -> {f.file_path}")
    if b.description:
        console.print(f"\n{b.description}")


@app.command()
def edit(
    book_id: str = typer.Argument(...),
    title: str | None = typer.Option(None, "--title"),
    author: list[str] | None = typer.Option(None, "--author", "-a"),
    tag: list[str] | None = typer.Option(None, "--tag", "-t"),
    status: ReadStatus | None = typer.Option(None, "--status", "-s"),
    rating: int | None = typer.Option(None, "--rating", "-r", min=1, max=5),
    library: Path | None = typer.Option(None, "--library", "-l"),
) -> None:
    """Update book metadata."""
    b = _service(library).update_book(
        book_id, title=title, authors=author, tags=tag, status=status, rating=rating
    )
    console.print(f"[green]Updated[/green] {b.id[:8]}: {b.title}")


@app.command()
def rm(
    book_id: str = typer.Argument(...),
    delete_files: bool = typer.Option(False, "--delete-files", help="Also delete files from disk"),
    library: Path | None = typer.Option(None, "--library", "-l"),
) -> None:
    """Remove a book from the library."""
    b = _service(library).delete_book(book_id, delete_files=delete_files)
    console.print(f"[red]Removed[/red] {b.id[:8]}: {b.title}")


@app.command()
def check(library: Path | None = typer.Option(None, "--library", "-l")) -> None:
    """Verify database records match files and hashes on disk."""
    report = _service(library).check_integrity()
    console.print(f"Missing files:   {len(report['missing_files'])}")
    for m in report["missing_files"]:
        console.print(f"  [red]{m}[/red]")
    console.print(f"Hash mismatches: {len(report['hash_mismatches'])}")
    for h in report["hash_mismatches"]:
        console.print(f"  [yellow]{h}[/yellow]")


@app.command()
def serve(
    host: str | None = typer.Option(None, "--host"),
    port: int | None = typer.Option(None, "--port"),
    library: Path | None = typer.Option(None, "--library", "-l"),
) -> None:
    """Start the web interface and API server."""
    cfg = Config.load(library_override=library)
    svc = LibraryService(cfg)
    svc.ensure_initialized()
    fastapi_app = create_app(svc)
    uvicorn.run(fastapi_app, host=host or cfg.host, port=port or cfg.port)

from __future__ import annotations

from datetime import datetime
from enum import Enum
from pydantic import BaseModel, Field


class ReadStatus(str, Enum):
    UNREAD = "unread"
    READING = "reading"
    FINISHED = "finished"


class BookFormat(BaseModel):
    id: str
    book_id: str
    format: str  # "epub" | "pdf"
    file_path: str  # relative to library_path
    file_size: int
    sha256: str
    page_count: int | None = None


class Book(BaseModel):
    id: str
    title: str
    sort_title: str
    authors: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    description: str | None = None
    publisher: str | None = None
    published_date: str | None = None
    language: str | None = None
    isbn: str | None = None
    rating: int | None = None
    read_status: ReadStatus = ReadStatus.UNREAD
    formats: list[BookFormat] = Field(default_factory=list)
    has_cover: bool = False
    created_at: datetime
    updated_at: datetime
    read_status: ReadStatus = ReadStatus.UNREAD
    reading_progress: str | None = None
    formats: list[BookFormat] = Field(default_factory=list)

class ExtractedMetadata(BaseModel):
    title: str
    authors: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    description: str | None = None
    publisher: str | None = None
    published_date: str | None = None
    language: str | None = None
    isbn: str | None = None
    page_count: int | None = None
    cover_bytes: bytes | None = None

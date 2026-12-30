from __future__ import annotations

import os
import tomllib
from pathlib import Path

from pydantic import BaseModel


def default_config_path() -> Path:
    if env := os.environ.get("BOOKMGR_CONFIG"):
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "bookmgr" / "config.toml"


class Config(BaseModel):
    library_path: Path = Path.home() / "BooksLibrary"
    host: str = "127.0.0.1"
    port: int = 8080

    @property
    def db_path(self) -> Path:
        return self.library_path / ".library.db"

    @property
    def covers_dir(self) -> Path:
        return self.library_path / ".covers"

    @property
    def books_dir(self) -> Path:
        return self.library_path / "books"

    @classmethod
    def load(cls, library_override: Path | None = None) -> Config:
        cfg_path = default_config_path()
        data: dict = {}
        if cfg_path.exists():
            with cfg_path.open("rb") as f:
                data = tomllib.load(f)
        if env_lib := os.environ.get("BOOKMGR_LIBRARY"):
            data["library_path"] = Path(env_lib).expanduser()
        if library_override is not None:
            data["library_path"] = library_override.expanduser().resolve()
        cfg = cls(**data)
        cfg.library_path = cfg.library_path.expanduser().resolve()
        return cfg

    def save(self) -> Path:
        cfg_path = default_config_path()
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        content = (
            f'library_path = "{self.library_path.as_posix()}"\n'
            f'host = "{self.host}"\n'
            f"port = {self.port}\n"
        )
        cfg_path.write_text(content, encoding="utf-8")
        return cfg_path

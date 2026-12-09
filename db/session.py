"""Engine/session factory driven by DATABASE_URL (Option B database decision).

Resolution order:
1. explicit ``database_url`` argument,
2. explicit ``db_path`` argument (file path or URL string),
3. ``DATABASE_URL`` environment variable,
4. default SQLite file from ``config.DB_PATH``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional, Union

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from config import DB_PATH


def normalize_database_url(url: str) -> str:
    """Translate common URL forms to SQLAlchemy + psycopg dialect URLs."""
    url = url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def resolve_database_url(
    db_path: Optional[Union[Path, str]] = None,
    database_url: Optional[str] = None,
) -> str:
    if database_url:
        return normalize_database_url(database_url)
    if db_path is not None:
        if isinstance(db_path, str) and "://" in db_path:
            return normalize_database_url(db_path)
        path = Path(db_path)
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve() if path.parent == Path(".") else path.resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{path.as_posix()}"
    env_url = os.getenv("DATABASE_URL", "").strip()
    if env_url:
        return normalize_database_url(env_url)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{DB_PATH.as_posix()}"


def create_engine_from_url(url: str) -> Engine:
    if url.startswith("sqlite"):
        return create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_pre_ping=True,
        )
    return create_engine(url, pool_pre_ping=True, future=True)

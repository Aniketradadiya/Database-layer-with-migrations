"""Application configuration settings."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    """Immutable configuration resolved from environment variables."""

    database_path: Path
    migrations_dir: Path
    host: str
    port: int
    debug: bool

    @classmethod
    def from_env(cls) -> "Settings":
        db_env = os.environ.get("DATABASE_PATH", "data/app.db")
        db_path = Path(db_env)
        if not db_path.is_absolute():
            db_path = BASE_DIR / db_path

        migrations_env = os.environ.get("MIGRATIONS_DIR", "migrations")
        migrations_dir = Path(migrations_env)
        if not migrations_dir.is_absolute():
            migrations_dir = BASE_DIR / migrations_dir

        return cls(
            database_path=db_path,
            migrations_dir=migrations_dir,
            host=os.environ.get("HOST", "127.0.0.1"),
            port=int(os.environ.get("PORT", "5000")),
            debug=os.environ.get("FLASK_DEBUG", "false").lower() in {"1", "true", "yes"},
        )

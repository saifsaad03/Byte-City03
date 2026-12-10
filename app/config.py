from __future__ import annotations

import os
from functools import lru_cache
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from dotenv import load_dotenv

load_dotenv()


def _parse_async_db_url(raw_url: str) -> tuple[str, dict]:
    """Convert a PostgreSQL URL (e.g. Neon) into an asyncpg SQLAlchemy URL + connect_args."""
    if not raw_url or not raw_url.strip():
        raise RuntimeError(
            "DATABASE_URL is not configured. Set DATABASE_URL in .env or environment variables."
        )

    url = raw_url.strip()
    if url.startswith("sqlite"):
        return url, {}

    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    elif not url.startswith("postgresql+asyncpg://"):
        raise RuntimeError("DATABASE_URL must be a valid PostgreSQL connection URL.")

    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    connect_args: dict = {}

    sslmode_vals = query.pop("sslmode", [])
    query.pop("channel_binding", None)
    if sslmode_vals and sslmode_vals[0].lower() in {"require", "verify-ca", "verify-full"}:
        connect_args["ssl"] = "require"

    clean_query = urlencode({k: v[0] for k, v in query.items()})
    clean_url = urlunparse(parsed._replace(query=clean_query))
    return clean_url, connect_args


class Settings:
    """Application settings loaded from environment variables."""

    def __init__(self) -> None:
        raw_db_url = os.getenv("DATABASE_URL", "")
        self.raw_database_url = raw_db_url
        self.database_url, self.db_connect_args = _parse_async_db_url(raw_db_url)
        self.app_env: str = os.getenv("APP_ENV", "development")
        self.log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()
        cors_raw = os.getenv("CORS_ORIGINS", "")
        self.cors_origins: list[str] = [
            origin.strip() for origin in cors_raw.split(",") if origin.strip()
        ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()

"""SQLAlchemy database engine and session management."""

from __future__ import annotations

import logging
import os
from collections.abc import Generator
from urllib.parse import urlsplit

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

logger = logging.getLogger("ambient.database")
_serverless_db_initialized = False


class Base(DeclarativeBase):
    """Base declarative class for all ORM models."""


def _postgres_connect_args(url: str) -> dict[str, object]:
    """Enable SSL automatically for non-local cloud PostgreSQL endpoints unless explicitly set."""
    if url.startswith("sqlite"):
        return {"check_same_thread": False}
    parsed = urlsplit(url)
    host = (parsed.hostname or "").strip().lower()
    if host and host not in {"localhost", "127.0.0.1", "postgres", "db"} and "sslmode=" not in url.lower():
        return {"sslmode": "require"}
    return {}


def build_engine(database_url: str | None = None):
    """Build a SQLAlchemy engine supporting PostgreSQL (with serverless pooling & SSL) and SQLite."""
    settings = get_settings()
    url = database_url or settings.DATABASE_URL
    connect_args = _postgres_connect_args(url)
    engine_kwargs: dict[str, object] = {
        "pool_pre_ping": True,
        "connect_args": connect_args,
    }
    if settings.is_vercel and not url.startswith("sqlite"):
        # Serverless workers should not hold persistent pooled connections across frozen containers.
        engine_kwargs["poolclass"] = NullPool

    return create_engine(url, **engine_kwargs)


engine = build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_serverless_database() -> None:
    """Idempotently initialize SQLite demo schema or verify cloud PostgreSQL connectivity."""
    global _serverless_db_initialized
    if _serverless_db_initialized:
        return

    settings = get_settings()
    import app.models  # noqa: F401 - register ORM metadata
    from app.models import User

    is_sqlite = settings.DATABASE_URL.startswith("sqlite")
    if is_sqlite:
        Base.metadata.create_all(bind=engine)
    else:
        # Cloud PostgreSQL schema must be managed by `alembic upgrade head`.
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    if is_sqlite or os.getenv("SEED_DEMO_PASSWORD"):
        with SessionLocal() as db:
            user_count = db.scalar(select(func.count()).select_from(User)) or 0
            if user_count == 0:
                try:
                    from scripts.seed import seed_database

                    seed_database(db)
                    logger.info("Initialized serverless database with idempotent demo seed.")
                except Exception as exc:
                    logger.warning("Skipping automatic serverless seed: %s", exc)
    _serverless_db_initialized = True


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    if get_settings().is_vercel and not _serverless_db_initialized:
        init_serverless_database()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_health() -> bool:
    """Run a lightweight connectivity check against the database."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False

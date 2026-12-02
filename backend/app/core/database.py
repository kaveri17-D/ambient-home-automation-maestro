"""SQLAlchemy database engine and session management."""

from __future__ import annotations

import logging
import os
from collections.abc import Generator

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

logger = logging.getLogger("ambient.database")
_serverless_db_initialized = False


class Base(DeclarativeBase):
    """Base declarative class for all ORM models."""


def build_engine(database_url: str | None = None):
    """Build a SQLAlchemy engine supporting PostgreSQL and SQLite."""
    url = database_url or get_settings().DATABASE_URL
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args=connect_args,
    )


engine = build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_serverless_database() -> None:
    """Idempotently initialize schema and demo data for ephemeral Vercel deployments."""
    global _serverless_db_initialized
    if _serverless_db_initialized:
        return

    settings = get_settings()
    import app.models  # noqa: F401 - register ORM metadata
    from app.models import User

    Base.metadata.create_all(bind=engine)
    if settings.DATABASE_URL.startswith("sqlite:////tmp") or settings.ENVIRONMENT != "production" or os.getenv("SEED_DEMO_PASSWORD"):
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

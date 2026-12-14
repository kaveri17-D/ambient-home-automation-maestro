"""Structured logging configuration with request/command correlation IDs."""

from __future__ import annotations

import contextvars
import logging
import sys
import uuid

_correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="-")


def get_correlation_id() -> str:
    return _correlation_id_var.get()


def set_correlation_id(value: str | None = None) -> str:
    cid = (value or "").strip() or uuid.uuid4().hex[:12]
    _correlation_id_var.set(cid)
    return cid


class _CorrelationFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = get_correlation_id()
        return True


def setup_logging(level: int = logging.INFO) -> None:
    """Configure root logger for structured backend output."""
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(correlation_id)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    handler.addFilter(_CorrelationFilter())

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()
    root.addHandler(handler)

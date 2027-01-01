"""Structured logging with request-scoped correlation.

Two output formats:

* ``LOG_JSON=true`` — one JSON object per line (container/aggregator friendly).
* default — a compact human-readable line for local development.

Every log record can carry the current ``request_id`` and ``user_id`` (held in
context vars set by the request middleware / auth dependency), so a single
request can be traced across the app without threading ids through call sites.
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings

# Correlation context, populated per request.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
user_id_var: ContextVar[int | None] = ContextVar("user_id", default=None)

# Attributes that are part of every LogRecord; anything else was added by the
# caller via ``extra=`` and is worth surfacing as structured fields.
_STANDARD_ATTRS = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "taskName", "message", "asctime",
    "request_id", "user_id",
}


class _ContextFilter(logging.Filter):
    """Attach the current request/user correlation ids to each record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        record.user_id = user_id_var.get()
        return True


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if getattr(record, "request_id", None):
            payload["request_id"] = record.request_id
        if getattr(record, "user_id", None) is not None:
            payload["user_id"] = record.user_id

        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value

        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


class _TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = f"{self.formatTime(record, '%H:%M:%S')} {record.levelname:<7} {record.name}: {record.getMessage()}"
        rid = getattr(record, "request_id", None)
        if rid:
            base = f"{base} [rid={rid}]"
        if record.exc_info:
            base = f"{base}\n{self.formatException(record.exc_info)}"
        return base


def configure_logging() -> None:
    """Install the root handler/formatter. Safe to call more than once."""
    root = logging.getLogger()
    root.setLevel(settings.log_level.upper())

    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(_ContextFilter())
    handler.setFormatter(_JsonFormatter() if settings.log_json else _TextFormatter())

    # Replace any handlers installed by earlier imports (e.g. uvicorn reload).
    root.handlers = [handler]

    # Route uvicorn's own loggers through the same handler instead of duplicating.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True

    # We emit a richer structured access line in RequestContextMiddleware. Uvicorn's
    # default access logger would duplicate it.
    logging.getLogger("uvicorn.access").disabled = True

    # Third-party HTTP clients log full request URLs at INFO, which can include
    # signed query capabilities (preview tokens, bundle URLs). Keep those
    # loggers at WARNING; our own access log records paths without query
    # strings (M3 token-leakage hardening).
    for noisy_http_logger in ("httpx", "httpcore", "urllib3"):
        logging.getLogger(noisy_http_logger).setLevel(logging.WARNING)

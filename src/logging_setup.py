"""Structured JSON logging with a built-in PII key filter."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import LOG_BLOCKED_KEYS


class _PIISafeFormatter(logging.Formatter):
    """Formats log records as single-line JSON while dropping any forbidden keys."""

    _STD_ATTRS = frozenset(logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys())

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key in self._STD_ATTRS or key.startswith("_"):
                continue
            if key.lower() in LOG_BLOCKED_KEYS:
                payload[key] = "[REDACTED]"
            else:
                payload[key] = value
        return json.dumps(payload, default=str)


def get_logger(name: str, log_file: Path | None = None, level: int = logging.INFO) -> logging.Logger:
    """Return a configured JSON logger without duplicate handlers."""
    logger = logging.getLogger(name)
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_PIISafeFormatter())
        logger.addHandler(handler)
        logger.propagate = False
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        existing_paths = {
            Path(h.baseFilename).resolve()
            for h in logger.handlers
            if isinstance(h, logging.FileHandler)
        }
        if log_file.resolve() not in existing_paths:
            fh = logging.FileHandler(log_file, encoding="utf-8")
            fh.setFormatter(_PIISafeFormatter())
            logger.addHandler(fh)
    return logger

"""Application logging configuration."""

from __future__ import annotations

import logging
import copy
import sys
from logging.handlers import RotatingFileHandler
from typing import TextIO

from .config import Settings

_HANDLER_MARKER = "_clerkship_bot_handler"
_MAX_BYTES = 2_000_000
_BACKUP_COUNT = 3


class _ConsoleFormatter(logging.Formatter):
    """Keep tracebacks in the file handler, not in the interactive console."""

    def format(self, record: logging.LogRecord) -> str:
        console_record = copy.copy(record)
        console_record.exc_info = None
        console_record.exc_text = None
        console_record.stack_info = None
        return super().format(console_record)


def _level(name: str, fallback: int) -> int:
    value = getattr(logging, name.upper(), None)
    return value if isinstance(value, int) else fallback


def configure_logging(settings: Settings, console_stream: TextIO | None = None) -> None:
    """Send detailed records to a rotating file and warnings/errors to stderr."""

    file_level = _level(settings.log_level, logging.INFO)
    console_level = _level(settings.console_log_level, logging.WARNING)
    root = logging.getLogger()
    root.setLevel(min(file_level, console_level))

    for handler in root.handlers[:]:
        if getattr(handler, _HANDLER_MARKER, False):
            root.removeHandler(handler)
            handler.close()

    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    console = logging.StreamHandler(console_stream or sys.stderr)
    console.setLevel(console_level)
    console.setFormatter(_ConsoleFormatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    setattr(console, _HANDLER_MARKER, True)
    root.addHandler(console)

    try:
        settings.log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            settings.log_file,
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
    except OSError as exc:
        root.warning("Could not open diagnostic log file %s: %s", settings.log_file, exc)
        return

    file_handler.setLevel(file_level)
    file_handler.setFormatter(formatter)
    setattr(file_handler, _HANDLER_MARKER, True)
    root.addHandler(file_handler)

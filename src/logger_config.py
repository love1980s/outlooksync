from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler


DEFAULT_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_BACKUP_COUNT = 5


def resolve_log_level(level: str | int | None) -> int:
    if isinstance(level, int):
        return level
    if isinstance(level, str):
        resolved = getattr(logging, level.strip().upper(), None)
        if isinstance(resolved, int):
            return resolved
    return logging.INFO


def setup_logging(
    log_dir: str | os.PathLike[str] = "logs",
    log_file: str = "outlook_sync.log",
    level: str | int | None = logging.INFO,
    max_bytes: int = DEFAULT_MAX_BYTES,
    backup_count: int = DEFAULT_BACKUP_COUNT,
) -> str:
    """Configure OutlookSync logging without duplicating owned handlers."""
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(os.fspath(log_dir), log_file)
    resolved_level = resolve_log_level(level)

    root = logging.getLogger()
    root.setLevel(resolved_level)
    for handler in list(root.handlers):
        if getattr(handler, "_outlooksync_handler", False):
            root.removeHandler(handler)
            handler.close()

    formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
        delay=True,
    )
    file_handler.setLevel(resolved_level)
    file_handler.setFormatter(formatter)
    file_handler._outlooksync_handler = True
    root.addHandler(file_handler)

    if sys.stderr is not None:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(resolved_level)
        console_handler.setFormatter(formatter)
        console_handler._outlooksync_handler = True
        root.addHandler(console_handler)

    # CalDAV failures are normalized and logged by src.caldav_client. Suppress
    # duplicate third-party messages, including its occasional CRITICAL hints.
    logging.getLogger("caldav").setLevel(logging.CRITICAL + 1)
    return log_path

"""Application logging. Logs to %LOCALAPPDATA%/RAWImageConverter/logs."""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from pathlib import Path


def log_directory() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return Path(base) / "RAWImageConverter" / "logs"
    return Path(os.path.expanduser("~")) / ".rawimageconverter" / "logs"


def configure(level: int = logging.INFO) -> Path:
    directory = log_directory()
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        directory = Path(os.path.expanduser("~"))
    logfile = directory / "rawimageconverter.log"

    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    fmt = logging.Formatter(
        "%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    try:
        file_handler = logging.handlers.RotatingFileHandler(
            logfile, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)
    except OSError:
        pass

    if sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(fmt)
        root.addHandler(stream)

    logging.getLogger("PIL").setLevel(logging.WARNING)
    return logfile


def install_excepthook() -> None:
    log = logging.getLogger("rawconverter.crash")

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.critical("Unhandled exception", exc_info=(exc_type, exc, tb))

    sys.excepthook = hook

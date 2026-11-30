"""The queue model's data item, free of any UI dependency."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum

from .metadata.reader import ImageInfo, human_size


class Status(str, Enum):
    WAITING = "Waiting"
    PROCESSING = "Processing"
    COMPLETED = "Completed"
    FAILED = "Failed"
    CANCELLED = "Cancelled"
    SKIPPED = "Skipped"

    @property
    def symbol(self) -> str:
        """A text marker, so status never depends on colour alone."""
        return {
            Status.WAITING: "-",
            Status.PROCESSING: ">",
            Status.COMPLETED: "OK",
            Status.FAILED: "!",
            Status.CANCELLED: "x",
            Status.SKIPPED: "/",
        }[self]


@dataclass
class QueueItem:
    path: str
    info: ImageInfo | None = None
    status: Status = Status.WAITING
    progress: int = 0
    output_format: str | None = None   # None means "use the global output format"
    output_path: str | None = None
    error: str | None = None
    thumbnail: object | None = None
    thumbnail_requested: bool = False
    info_loaded: bool = False
    seconds: float = 0.0

    @property
    def filename(self) -> str:
        return os.path.basename(self.path)

    @property
    def folder(self) -> str:
        return os.path.dirname(self.path)

    @property
    def extension(self) -> str:
        return os.path.splitext(self.path)[1].lower().lstrip(".").upper()

    @property
    def file_size(self) -> int:
        if self.info and self.info.file_size:
            return self.info.file_size
        try:
            return os.path.getsize(self.path)
        except OSError:
            return 0

    @property
    def size_text(self) -> str:
        return human_size(self.file_size)

    @property
    def resolution_text(self) -> str:
        if self.info and self.info.resolution:
            return self.info.resolution
        return "..." if not self.info_loaded else "unknown"

    @property
    def is_raw(self) -> bool:
        from .formats import is_raw
        return is_raw(self.path)

    def effective_format(self, default_format: str) -> str:
        return self.output_format or default_format

    def reset(self) -> None:
        self.status = Status.WAITING
        self.progress = 0
        self.error = None
        self.output_path = None
        self.seconds = 0.0

"""Background folder scanning, so big folders never block the window."""
from __future__ import annotations

import os

from PySide6.QtCore import QObject, QRunnable, Signal

from ..formats import is_supported

CHUNK = 250


class ScanSignals(QObject):
    found = Signal(list)       # list[str] of supported image paths
    finished = Signal(int)     # total found
    failed = Signal(str)


class ScanTask(QRunnable):
    """Walk files and folders and report supported images in chunks."""

    def __init__(self, paths, recursive: bool = True):
        super().__init__()
        self.paths = list(paths)
        self.recursive = recursive
        self.signals = ScanSignals()
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:  # pragma: no cover - exercised through the UI
        total = 0
        batch: list[str] = []
        try:
            for entry in self.paths:
                if self._cancelled:
                    break
                if os.path.isfile(entry):
                    if is_supported(entry):
                        batch.append(os.path.abspath(entry))
                elif os.path.isdir(entry):
                    for found in walk_folder(entry, self.recursive):
                        if self._cancelled:
                            break
                        batch.append(found)
                        if len(batch) >= CHUNK:
                            total += len(batch)
                            self.signals.found.emit(batch)
                            batch = []
                if len(batch) >= CHUNK:
                    total += len(batch)
                    self.signals.found.emit(batch)
                    batch = []
            if batch:
                total += len(batch)
                self.signals.found.emit(batch)
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        self.signals.finished.emit(total)


def walk_folder(folder: str, recursive: bool = True):
    """Yield supported image paths inside ``folder``, sorted for stable order."""
    if not recursive:
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return
        for name in names:
            path = os.path.join(folder, name)
            if os.path.isfile(path) and is_supported(path):
                yield os.path.abspath(path)
        return
    for root, directories, files in os.walk(folder):
        directories.sort()
        for name in sorted(files):
            path = os.path.join(root, name)
            if is_supported(path):
                yield os.path.abspath(path)

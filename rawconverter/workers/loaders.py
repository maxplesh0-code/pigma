"""Background thumbnail, metadata and preview loading."""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from ..metadata.reader import read_info
from ..preview.cache import preview, thumbnail
from ..raw_processor.raw_params import RawSettings

log = logging.getLogger(__name__)


class _Signals(QObject):
    thumbnail_ready = Signal(str, object)
    info_ready = Signal(str, object)
    preview_ready = Signal(str, object, int)
    preview_failed = Signal(str, str, int)
    edit_ready = Signal(str, object, int)


class _ThumbnailTask(QRunnable):
    def __init__(self, signals: _Signals, path: str, size: int):
        super().__init__()
        self.signals, self.path, self.size = signals, path, size

    def run(self) -> None:
        try:
            array = thumbnail(self.path, self.size)
        except Exception as exc:
            log.debug("Thumbnail task failed for %s: %s", self.path, exc)
            array = None
        self.signals.thumbnail_ready.emit(self.path, array)


class _InfoTask(QRunnable):
    def __init__(self, signals: _Signals, path: str):
        super().__init__()
        self.signals, self.path = signals, path

    def run(self) -> None:
        try:
            info = read_info(self.path)
        except Exception as exc:
            log.debug("Metadata task failed for %s: %s", self.path, exc)
            info = None
        self.signals.info_ready.emit(self.path, info)


class _PreviewTask(QRunnable):
    def __init__(self, signals: _Signals, path: str, raw_settings: RawSettings,
                 generation: int, preserve_orientation: bool):
        super().__init__()
        self.signals = signals
        self.path = path
        self.raw_settings = raw_settings
        self.generation = generation
        self.preserve_orientation = preserve_orientation

    def run(self) -> None:
        try:
            image = preview(self.path, self.raw_settings,
                            preserve_orientation=self.preserve_orientation)
        except Exception as exc:
            self.signals.preview_failed.emit(self.path, str(exc), self.generation)
            return
        self.signals.preview_ready.emit(self.path, image, self.generation)


class _EditTask(QRunnable):
    """Apply colour correction to an already decoded preview, off the UI thread."""

    def __init__(self, signals: _Signals, path: str, image, adjustments,
                 generation: int):
        super().__init__()
        self.signals = signals
        self.path = path
        self.image = image
        self.adjustments = adjustments
        self.generation = generation

    def run(self) -> None:
        from ..color_correction.pipeline import apply_adjustments
        try:
            edited = apply_adjustments(self.image, self.adjustments)
        except Exception as exc:
            log.debug("Edit preview failed for %s: %s", self.path, exc)
            edited = self.image
        self.signals.edit_ready.emit(self.path, edited, self.generation)


class LoaderPool(QObject):
    """Thread pool for list thumbnails, metadata and the big preview image."""

    thumbnail_ready = Signal(str, object)
    info_ready = Signal(str, object)
    preview_ready = Signal(str, object, int)
    preview_failed = Signal(str, str, int)
    edit_ready = Signal(str, object, int)

    def __init__(self, parent=None, threads: int = 3):
        super().__init__(parent)
        self._signals = _Signals()
        self._signals.thumbnail_ready.connect(self.thumbnail_ready)
        self._signals.info_ready.connect(self.info_ready)
        self._signals.preview_ready.connect(self.preview_ready)
        self._signals.preview_failed.connect(self.preview_failed)
        self._signals.edit_ready.connect(self.edit_ready)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, threads))
        self.preview_pool = QThreadPool(self)
        self.preview_pool.setMaxThreadCount(1)
        self._generation = 0

    def request_thumbnail(self, path: str, size: int) -> None:
        self.pool.start(_ThumbnailTask(self._signals, path, size))

    def request_info(self, path: str) -> None:
        self.pool.start(_InfoTask(self._signals, path))

    def request_preview(self, path: str, raw_settings: RawSettings,
                        preserve_orientation: bool = True) -> int:
        """Start a preview job. Older jobs become stale and are ignored."""
        self._generation += 1
        self.preview_pool.start(
            _PreviewTask(self._signals, path, raw_settings, self._generation,
                         preserve_orientation))
        return self._generation

    def request_edit(self, path: str, image, adjustments) -> int:
        """Render the edited preview in the background."""
        self._generation += 1
        self.preview_pool.start(
            _EditTask(self._signals, path, image, adjustments, self._generation))
        return self._generation

    @property
    def generation(self) -> int:
        return self._generation

    def shutdown(self) -> None:
        self.pool.clear()
        self.preview_pool.clear()
        self.pool.waitForDone(3000)
        self.preview_pool.waitForDone(3000)

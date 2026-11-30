"""Batch conversion controller: parallel, pausable, cancellable."""
from __future__ import annotations

import logging
import threading
import time

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from ..image_converter.converter import ConversionRequest, ConversionResult, convert

log = logging.getLogger(__name__)


class _TaskSignals(QObject):
    started = Signal(str)
    progress = Signal(str, int)
    finished = Signal(object)


class _ConvertTask(QRunnable):
    def __init__(self, signals: _TaskSignals, request: ConversionRequest,
                 cancel: threading.Event, resume: threading.Event):
        super().__init__()
        self.signals = signals
        self.request = request
        self._cancel = cancel
        self._resume = resume

    def _wait_while_paused(self) -> None:
        while not self._resume.is_set():
            if self._cancel.is_set():
                return
            self._resume.wait(0.1)

    def run(self) -> None:
        source = self.request.source
        self._wait_while_paused()
        if self._cancel.is_set():
            self.signals.finished.emit(
                ConversionResult(source, False, error="Cancelled"))
            return
        self.signals.started.emit(source)
        try:
            result = convert(
                self.request,
                should_cancel=self._cancel.is_set,
                progress=lambda fraction: self.signals.progress.emit(
                    source, int(fraction * 100)),
            )
        except Exception as exc:  # defensive: convert() already catches
            log.exception("Batch task crashed on %s", source)
            result = ConversionResult(source, False, error=str(exc))
        self.signals.finished.emit(result)


class BatchRunner(QObject):
    """Runs a list of conversion requests across a bounded thread pool."""

    started = Signal(int)                 # total files
    item_started = Signal(str)
    item_progress = Signal(str, int)
    item_finished = Signal(object)        # ConversionResult
    progress = Signal(int, int)           # done, total
    finished = Signal(object)             # summary dict
    paused_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._signals = _TaskSignals()
        self._signals.started.connect(self.item_started)
        self._signals.progress.connect(self.item_progress)
        self._signals.finished.connect(self._on_item_finished)
        self._pool: QThreadPool | None = None
        self._cancel = threading.Event()
        self._resume = threading.Event()
        self._resume.set()
        self._total = 0
        self._done = 0
        self._succeeded = 0
        self._failed = 0
        self._cancelled = 0
        self._started_at = 0.0
        self._running = False
        self._results: list[ConversionResult] = []

    # -- state --------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._running

    @property
    def paused(self) -> bool:
        return not self._resume.is_set()

    @property
    def results(self) -> list:
        return list(self._results)

    def elapsed(self) -> float:
        return max(0.0, time.perf_counter() - self._started_at) if self._started_at else 0.0

    def speed(self) -> float:
        """Finished files per second."""
        elapsed = self.elapsed()
        return (self._done / elapsed) if elapsed > 0.2 and self._done else 0.0

    def eta_seconds(self) -> float | None:
        speed = self.speed()
        if not speed:
            return None
        remaining = max(0, self._total - self._done)
        return remaining / speed

    # -- control ------------------------------------------------------------
    def start(self, requests, parallel: int = 2) -> None:
        if self._running:
            raise RuntimeError("A batch is already running")
        requests = list(requests)
        self._cancel.clear()
        self._resume.set()
        self._total = len(requests)
        self._done = self._succeeded = self._failed = self._cancelled = 0
        self._results = []
        self._started_at = time.perf_counter()
        self._running = bool(requests)

        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max(1, int(parallel)))
        self.started.emit(self._total)
        if not requests:
            self._running = False
            self.finished.emit(self.summary())
            return
        for request in requests:
            self._pool.start(_ConvertTask(self._signals, request,
                                          self._cancel, self._resume))

    def pause(self) -> None:
        if self._running and not self.paused:
            self._resume.clear()
            self.paused_changed.emit(True)

    def resume(self) -> None:
        if self._running and self.paused:
            self._resume.set()
            self.paused_changed.emit(False)

    def toggle_pause(self) -> None:
        self.resume() if self.paused else self.pause()

    def cancel(self) -> None:
        if self._running:
            self._cancel.set()
            self._resume.set()

    def wait(self, milliseconds: int = 30000) -> bool:
        if self._pool is None:
            return True
        return self._pool.waitForDone(milliseconds)

    # -- aggregation --------------------------------------------------------
    def _on_item_finished(self, result: ConversionResult) -> None:
        self._done += 1
        self._results.append(result)
        if result.success:
            self._succeeded += 1
        elif (result.error or "").lower().startswith("cancel"):
            self._cancelled += 1
        else:
            self._failed += 1
        self.item_finished.emit(result)
        self.progress.emit(self._done, self._total)
        if self._done >= self._total:
            self._running = False
            self._resume.set()
            self.finished.emit(self.summary())

    def summary(self) -> dict:
        return {
            "total": self._total,
            "succeeded": self._succeeded,
            "failed": self._failed,
            "cancelled": self._cancelled,
            "seconds": self.elapsed(),
            "cancel_requested": self._cancel.is_set(),
        }

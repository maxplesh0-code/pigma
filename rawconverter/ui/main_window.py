"""Main window: import, preview, edit, choose output, convert."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, APP_VERSION
from ..color_correction import auto as auto_correction
from ..formats import extension_filter_string
from ..image_converter.converter import ConversionRequest
from ..image_converter.naming import common_root_of, resolve_output_path
from ..image_converter.output_settings import STRUCTURE_MIRROR
from ..logging_setup import log_directory
from ..metadata.reader import human_size
from ..preview.cache import clear_caches
from ..queue_item import Status
from ..settings.settings import AppSettings, recommended_workers
from ..widgets.edit_panel import EditPanel
from ..widgets.output_panel import OutputPanel
from ..widgets.preview_panel import PreviewPanel
from ..widgets.queue_model import (
    COL_NAME,
    FILTERS,
    PATH_ROLE,
    QueueFilterProxy,
    QueueModel,
)
from ..widgets.queue_view import QueueView
from ..widgets.raw_panel import RawPanel
from ..workers.batch import BatchRunner
from ..workers.loaders import LoaderPool
from ..workers.scanner import ScanTask
from .history_dialog import HistoryDialog
from .info_dialog import InfoDialog
from .settings_dialog import SettingsDialog
from .theme import apply_theme

log = logging.getLogger(__name__)


def open_in_explorer(path: str) -> None:
    """Open a file or folder in the system file manager."""
    if not path:
        return
    try:
        if sys.platform == "win32" and os.path.exists(path):
            if os.path.isdir(path):
                os.startfile(path)  # noqa: S606 - documented Windows API
            else:
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            return
    except Exception as exc:
        log.debug("Explorer call failed for %s: %s", path, exc)
    target = path if os.path.isdir(path) else os.path.dirname(path)
    QDesktopServices.openUrl(QUrl.fromLocalFile(target))


def open_file(path: str) -> None:
    if path and os.path.exists(path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))


class MainWindow(QMainWindow):
    """The whole application window."""

    def __init__(self, settings: AppSettings | None = None, parent=None):
        super().__init__(parent)
        self.settings = settings or AppSettings()
        self.theme_name = "light"
        self._preview_path: str | None = None
        self._preview_original = None
        self._preview_generation = 0
        self._edit_generation = 0
        self._history = self.settings.history()
        self._converting_paths: list[str] = []
        self._scan_tasks: list[ScanTask] = []
        self._skipped = 0

        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self.resize(1280, 820)
        self.setMinimumSize(900, 560)

        self.model = QueueModel(self)
        self.proxy = QueueFilterProxy(self)
        self.proxy.setSourceModel(self.model)
        self.view = QueueView(self)
        self.view.setModel(self.proxy)

        self.preview_panel = PreviewPanel(self)
        self.edit_panel = EditPanel(self)
        self.raw_panel = RawPanel(self)
        self.output_panel = OutputPanel(self)

        self.loaders = LoaderPool(self, threads=max(2, min(4, (os.cpu_count() or 2))))
        self.batch = BatchRunner(self)

        self._build_actions()
        self._build_toolbar()
        self._build_layout()
        self._build_status_bar()
        self._connect()
        self._load_settings()

        self._thumb_timer = QTimer(self)
        self._thumb_timer.setInterval(150)
        self._thumb_timer.timeout.connect(self._request_visible_metadata)
        self._thumb_timer.start()

        self._tick = QTimer(self)
        self._tick.setInterval(500)
        self._tick.timeout.connect(self._update_rate_labels)

        self._update_queue_summary()
        self._update_controls()

    # -- construction -------------------------------------------------------
    def _action(self, text: str, slot, shortcut=None, tip: str = "") -> QAction:
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.setToolTip(tip or text)
        action.setStatusTip(tip or text)
        action.triggered.connect(slot)
        return action

    def _build_actions(self) -> None:
        self.add_files_action = self._action(
            "Add &Files...", self.add_files, "Ctrl+O", "Add image files to the queue")
        self.add_folder_action = self._action(
            "Add F&older...", self.add_folder, "Ctrl+Shift+O",
            "Add every image in a folder and its subfolders")
        self.remove_action = self._action(
            "&Remove Selected", self.remove_selected, QKeySequence.Delete,
            "Remove the selected images from the queue")
        self.remove_completed_action = self._action(
            "Remove &Completed", self.remove_completed, None,
            "Remove images that have been converted")
        self.clear_action = self._action(
            "Clear &Queue", self.clear_queue, None, "Remove every image from the queue")
        self.open_output_action = self._action(
            "Open &Output Folder", self.open_output_folder, "Ctrl+Shift+E",
            "Open the destination folder")
        self.exit_action = self._action("E&xit", self.close, "Alt+F4", "Close the application")

        self.select_all_action = self._action(
            "Select &All", self.view.selectAll, QKeySequence.SelectAll,
            "Select every image in the list")
        self.undo_action = self._action(
            "&Undo adjustment", self.edit_panel.undo, QKeySequence.Undo,
            "Undo the last adjustment")
        self.redo_action = self._action(
            "&Redo adjustment", self.edit_panel.redo, QKeySequence.Redo,
            "Redo the last undone adjustment")
        self.reset_action = self._action(
            "Reset ad&justments", self.edit_panel.reset_all, "Ctrl+R",
            "Return every adjustment to neutral")
        self.settings_action = self._action(
            "&Settings...", self.open_settings, "Ctrl+,", "Change application settings")

        self.convert_all_action = self._action(
            "&Convert All", self.convert_all, "F5", "Convert every queued image")
        self.convert_selected_action = self._action(
            "Convert &Selected", self.convert_selected, "Ctrl+F5",
            "Convert only the selected images")
        self.pause_action = self._action(
            "&Pause", self.toggle_pause, "F6", "Pause or resume the current batch")
        self.cancel_action = self._action(
            "Ca&ncel", self.cancel_conversion, "F7", "Stop the current batch")
        self.history_action = self._action(
            "Conversion &History...", self.show_history, "Ctrl+H",
            "Show what has been converted")

        self.fit_action = self._action(
            "&Fit to Window", self.preview_panel.fit_to_window, "Ctrl+0",
            "Fit the preview to the window")
        self.actual_action = self._action(
            "&Actual Size", self.preview_panel.actual_size, "Ctrl+1",
            "Show the preview at actual size")
        self.next_action = self._action(
            "&Next Image", lambda: self.view.step_selection(1), "PgDown",
            "Select the next image")
        self.previous_action = self._action(
            "&Previous Image", lambda: self.view.step_selection(-1), "PgUp",
            "Select the previous image")

        self.about_action = self._action("&About", self.show_about, None,
                                         "About this application")
        self.log_action = self._action("Open &Log Folder", self.open_log_folder, None,
                                       "Open the folder holding the log file")

        menu = self.menuBar()
        file_menu = menu.addMenu("&File")
        for action in (self.add_files_action, self.add_folder_action):
            file_menu.addAction(action)
        file_menu.addSeparator()
        for action in (self.remove_action, self.remove_completed_action,
                       self.clear_action):
            file_menu.addAction(action)
        file_menu.addSeparator()
        file_menu.addAction(self.open_output_action)
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

        edit_menu = menu.addMenu("&Edit")
        for action in (self.select_all_action, self.undo_action, self.redo_action,
                       self.reset_action):
            edit_menu.addAction(action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.settings_action)

        convert_menu = menu.addMenu("&Convert")
        for action in (self.convert_all_action, self.convert_selected_action,
                       self.pause_action, self.cancel_action):
            convert_menu.addAction(action)
        convert_menu.addSeparator()
        convert_menu.addAction(self.history_action)

        view_menu = menu.addMenu("&View")
        for action in (self.fit_action, self.actual_action, self.previous_action,
                       self.next_action):
            view_menu.addAction(action)
        view_menu.addSeparator()
        theme_menu = view_menu.addMenu("&Theme")
        self.theme_group = QActionGroup(self)
        from ..settings.settings import THEMES, THEME_LABELS
        for theme in THEMES:
            action = QAction(THEME_LABELS[theme], self, checkable=True)
            action.setData(theme)
            action.triggered.connect(lambda _=False, t=theme: self.set_theme(t))
            self.theme_group.addAction(action)
            theme_menu.addAction(action)

        help_menu = menu.addMenu("&Help")
        help_menu.addAction(self.log_action)
        help_menu.addAction(self.about_action)

    def _build_toolbar(self) -> None:
        bar = QToolBar("Main", self)
        bar.setObjectName("MainToolBar")
        bar.setMovable(False)
        bar.setToolButtonStyle(Qt.ToolButtonTextOnly)
        bar.addAction(self.add_files_action)
        bar.addAction(self.add_folder_action)
        bar.addSeparator()
        bar.addAction(self.remove_action)
        bar.addAction(self.clear_action)
        bar.addSeparator()

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search file names")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMaximumWidth(220)
        self.search_edit.setToolTip("Show only files whose name contains this text")
        self.search_edit.setAccessibleName("Search file names")
        bar.addWidget(self.search_edit)

        self.filter_combo = QComboBox()
        self.filter_combo.addItems(FILTERS)
        self.filter_combo.setToolTip("Filter the list")
        self.filter_combo.setAccessibleName("Filter")
        bar.addWidget(self.filter_combo)
        self.addToolBar(bar)
        self.toolbar = bar

    def _build_layout(self) -> None:
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(4, 4, 4, 4)
        left_layout.setSpacing(4)
        left_layout.addWidget(self.view, 1)
        self.queue_summary = QLabel()
        self.queue_summary.setToolTip("Number of images, how many are RAW and total size")
        left_layout.addWidget(self.queue_summary)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.output_panel, "Output")
        self.tabs.addTab(self.edit_panel, "Colour")
        self.tabs.addTab(self.raw_panel, "RAW")
        self.tabs.setMinimumWidth(300)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(self.preview_panel)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 4)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([700, 420, 330])
        self.splitter = splitter

        self.convert_button = QPushButton("CONVERT ALL")
        self.convert_button.setToolTip("Convert every queued image (F5)")
        self.convert_button.setMinimumHeight(30)
        self.convert_button.setDefault(True)
        self.convert_button.clicked.connect(self.convert_all)

        self.convert_selected_button = QPushButton("Convert selected")
        self.convert_selected_button.setToolTip("Convert only the selected images")
        self.convert_selected_button.clicked.connect(self.convert_selected)

        self.pause_button = QPushButton("Pause")
        self.pause_button.setToolTip("Pause or resume the batch (F6)")
        self.pause_button.clicked.connect(self.toggle_pause)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setToolTip("Stop converting (F7)")
        self.cancel_button.clicked.connect(self.cancel_conversion)

        self.overall_progress = QProgressBar()
        self.overall_progress.setRange(0, 100)
        self.overall_progress.setValue(0)
        self.overall_progress.setFormat("%p%")
        self.overall_progress.setToolTip("Overall progress of the batch")
        self.overall_progress.setAccessibleName("Overall progress")

        action_row = QHBoxLayout()
        action_row.setContentsMargins(6, 2, 6, 4)
        action_row.addWidget(self.convert_button)
        action_row.addWidget(self.convert_selected_button)
        action_row.addWidget(self.pause_button)
        action_row.addWidget(self.cancel_button)
        action_row.addWidget(self.overall_progress, 1)

        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        central_layout.addWidget(splitter, 1)
        central_layout.addLayout(action_row)
        self.setCentralWidget(central)

    def _build_status_bar(self) -> None:
        self.status_message = QLabel("Ready")
        self.status_current = QLabel("")
        self.status_rate = QLabel("")
        bar = self.statusBar()
        bar.addWidget(self.status_message, 1)
        bar.addPermanentWidget(self.status_current)
        bar.addPermanentWidget(self.status_rate)

    def _connect(self) -> None:
        self.search_edit.textChanged.connect(self.proxy.set_search)
        self.filter_combo.currentTextChanged.connect(self.proxy.set_filter)
        self.model.countChanged.connect(self._update_queue_summary)
        self.model.countChanged.connect(self._update_controls)

        selection = self.view.selectionModel()
        selection.currentRowChanged.connect(self._on_current_changed)
        selection.selectionChanged.connect(lambda *_: self._update_controls())

        self.view.filesDropped.connect(self.import_paths)
        self.view.previewRequested.connect(self.view.select_path)
        self.view.openImageRequested.connect(open_file)
        self.view.openFolderRequested.connect(open_in_explorer)
        self.view.openConvertedRequested.connect(self._open_converted)
        self.view.openOutputFolderRequested.connect(self.open_output_folder)
        self.view.convertRequested.connect(self.convert_paths)
        self.view.formatChangeRequested.connect(self._change_format)
        self.view.removeRequested.connect(self._remove_paths)
        self.view.infoRequested.connect(self.show_info)

        self.preview_panel.previousRequested.connect(lambda: self.view.step_selection(-1))
        self.preview_panel.nextRequested.connect(lambda: self.view.step_selection(1))

        self.edit_panel.adjustmentsChanged.connect(self._on_adjustments_changed)
        self.edit_panel.applyToggled.connect(self._on_apply_toggled)
        self.edit_panel.autoRequested.connect(self._on_auto_requested)

        self.raw_panel.rawSettingsChanged.connect(self._on_raw_changed)
        self.output_panel.outputSettingsChanged.connect(self._on_output_changed)
        self.output_panel.openFolderRequested.connect(self.open_output_folder)

        self.loaders.thumbnail_ready.connect(self.model.set_thumbnail)
        self.loaders.info_ready.connect(self._on_info_ready)
        self.loaders.preview_ready.connect(self._on_preview_ready)
        self.loaders.preview_failed.connect(self._on_preview_failed)
        self.loaders.edit_ready.connect(self._on_edit_ready)

        self.batch.item_started.connect(self._on_item_started)
        self.batch.item_progress.connect(self.model.set_progress)
        self.batch.item_finished.connect(self._on_item_finished)
        self.batch.progress.connect(self._on_batch_progress)
        self.batch.finished.connect(self._on_batch_finished)
        self.batch.paused_changed.connect(self._on_paused_changed)

    def _load_settings(self) -> None:
        self.output_panel.set_settings(self.settings.output_settings())
        self.raw_panel.set_settings(self.settings.raw_settings())
        self.edit_panel.set_adjustments(self.settings.adjustments(), push_undo=False)
        self.edit_panel.set_apply_enabled(self.settings.apply_color_correction)
        self.model.set_default_format(self.output_panel.settings().format)
        self.model.thumbnail_size = self.settings.thumbnail_size
        self.view.configure_columns(self.settings.thumbnail_size)
        self.set_theme(self.settings.theme, save=False)
        if self.settings.remember_geometry:
            geometry = self.settings.geometry()
            if geometry:
                self.restoreGeometry(geometry)
            state = self.settings.window_state()
            if state:
                self.restoreState(state)

    # -- importing ----------------------------------------------------------
    def add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add images", self.settings.last_input_dir,
            extension_filter_string())
        if paths:
            self.settings.last_input_dir = os.path.dirname(paths[0])
            self.import_paths(paths)

    def add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Add folder", self.settings.last_input_dir)
        if folder:
            self.settings.last_input_dir = folder
            self.import_paths([folder])

    def import_paths(self, paths) -> None:
        """Scan files and folders in the background and add what is supported."""
        paths = [p for p in paths if p]
        if not paths:
            self.add_files()
            return
        task = ScanTask(paths, recursive=True)
        task.signals.found.connect(self._on_files_found)
        task.signals.finished.connect(self._on_scan_finished)
        task.signals.finished.connect(
            lambda _total, t=task: self._scan_tasks.remove(t)
            if t in self._scan_tasks else None)
        task.signals.failed.connect(
            lambda message: self.status_message.setText(f"Import failed: {message}"))
        self._scan_tasks.append(task)
        self.status_message.setText("Looking for images...")
        self.loaders.pool.start(task)

    def _on_files_found(self, paths: list) -> None:
        added = self.model.add_paths(paths)
        if added:
            self._update_queue_summary()
            if not self.view.currentIndex().isValid():
                self.view.selectRow(0)

    def _on_scan_finished(self, total: int) -> None:
        counts = self.model.counts()
        if total == 0:
            self.status_message.setText("No supported images found")
        else:
            self.status_message.setText(
                f"Found {total} file{'s' if total != 1 else ''}, "
                f"{counts['total']} in the queue")
        self._update_queue_summary()
        self._update_controls()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls()
                 if url.isLocalFile()]
        if paths:
            self.import_paths(paths)
        event.acceptProposedAction()

    # -- queue management ---------------------------------------------------
    def _selected_rows(self) -> list:
        return [self.proxy.mapToSource(index).row()
                for index in self.view.selectionModel().selectedRows()]

    def remove_selected(self) -> None:
        rows = self._selected_rows()
        if rows:
            self.model.remove_rows(rows)
            self._update_queue_summary()

    def _remove_paths(self, paths) -> None:
        rows = [self.model.row_for_path(path) for path in paths]
        self.model.remove_rows([row for row in rows if row >= 0])
        self._update_queue_summary()

    def remove_completed(self) -> None:
        removed = self.model.remove_by_status({Status.COMPLETED})
        self.status_message.setText(f"Removed {removed} converted image(s)")
        self._update_queue_summary()

    def clear_queue(self) -> None:
        if not self.model.items:
            return
        if self.batch.running:
            QMessageBox.information(self, APP_NAME,
                                    "Stop the current batch before clearing the queue.")
            return
        answer = QMessageBox.question(
            self, "Clear queue",
            f"Remove all {len(self.model.items)} images from the queue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            self.model.clear()
            self.preview_panel.clear()
            clear_caches()
            self._update_queue_summary()

    def _change_format(self, paths, fmt) -> None:
        rows = [self.model.row_for_path(path) for path in paths]
        self.model.set_output_format([row for row in rows if row >= 0], fmt)

    # -- preview ------------------------------------------------------------
    def _on_current_changed(self, current, _previous) -> None:
        path = current.data(PATH_ROLE) if current.isValid() else None
        if not path:
            self.preview_panel.clear()
            return
        self._load_preview(path)
        self._update_controls()

    def _load_preview(self, path: str) -> None:
        self._preview_path = path
        self._preview_original = None
        self.preview_panel.show_message("Developing preview...")
        item = self.model.item_for_path(path)
        if item is not None and not item.info_loaded:
            self.loaders.request_info(path)
        self.preview_panel.info_label.setText(self._info_text(item))
        self._preview_generation = self.loaders.request_preview(
            path, self.raw_panel.settings(),
            self.output_panel.settings().preserve_orientation)

    def _info_text(self, item) -> str:
        if item is None:
            return ""
        parts = [item.filename]
        if item.info:
            if item.info.resolution:
                parts.append(item.info.resolution)
            if item.info.megapixels:
                parts.append(f"{item.info.megapixels} MP")
            parts.append(human_size(item.file_size))
            for value in (item.info.camera_model, item.info.lens):
                if value:
                    parts.append(value)
            exposure = [str(v) for v in (
                f"ISO {item.info.iso}" if item.info.iso else None,
                item.info.shutter_speed, item.info.aperture,
                item.info.focal_length) if v]
            if exposure:
                parts.append(" ".join(exposure))
        return "  |  ".join(parts)

    def _on_preview_ready(self, path: str, image, generation: int) -> None:
        if generation != self._preview_generation or path != self._preview_path:
            return
        self._preview_original = image
        item = self.model.item_for_path(path)
        self.preview_panel.set_images(path, image, image, self._info_text(item))
        if self.edit_panel.apply_enabled() and not self.edit_panel.adjustments().is_neutral():
            self._refresh_edited_preview()

    def _on_preview_failed(self, path: str, message: str, generation: int) -> None:
        if generation != self._preview_generation:
            return
        self.preview_panel.show_message(f"Cannot preview this file:\n{message}")
        self.status_message.setText(f"Preview failed: {message}")

    def _refresh_edited_preview(self) -> None:
        if self._preview_original is None or not self._preview_path:
            return
        if not self.edit_panel.apply_enabled():
            self.preview_panel.set_edited(self._preview_original)
            return
        adjustments = self.edit_panel.adjustments()
        if adjustments.is_neutral():
            self.preview_panel.set_edited(self._preview_original)
            return
        self._edit_generation = self.loaders.request_edit(
            self._preview_path, self._preview_original, adjustments)

    def _on_edit_ready(self, path: str, image, generation: int) -> None:
        if path != self._preview_path or generation != self._edit_generation:
            return
        self.preview_panel.set_edited(image)

    def _on_adjustments_changed(self, _adjustments) -> None:
        self._refresh_edited_preview()
        self.undo_action.setEnabled(self.edit_panel.undo_button.isEnabled())
        self.redo_action.setEnabled(self.edit_panel.redo_button.isEnabled())

    def _on_apply_toggled(self, enabled: bool) -> None:
        self.settings.apply_color_correction = enabled
        self._refresh_edited_preview()
        self.status_message.setText(
            "Colour correction will be applied when converting" if enabled
            else "Converting without extra colour correction")

    def _on_auto_requested(self, kind: str) -> None:
        if self._preview_original is None:
            self.status_message.setText("Select an image first")
            return
        base = self.edit_panel.adjustments()
        function = {
            "colour": auto_correction.auto_color,
            "white_balance": auto_correction.auto_white_balance,
            "exposure": auto_correction.auto_exposure,
            "contrast": auto_correction.auto_contrast,
        }.get(kind, auto_correction.auto_color)
        try:
            result = function(self._preview_original, base)
        except Exception as exc:
            log.exception("Automatic correction failed")
            self.status_message.setText(f"Automatic correction failed: {exc}")
            return
        self.edit_panel.set_apply_enabled(True)
        self.edit_panel.set_adjustments(result)
        self.status_message.setText("Automatic correction applied")

    def _on_raw_changed(self, _settings) -> None:
        self.settings.save_raw_settings(self.raw_panel.settings())
        if self._preview_path:
            self._load_preview(self._preview_path)

    def _on_output_changed(self, settings) -> None:
        self.model.set_default_format(settings.format)
        self.settings.save_output_settings(settings)
        self._update_controls()

    # -- metadata and thumbnails -------------------------------------------
    def _request_visible_metadata(self) -> None:
        if not self.model.items:
            return
        rectangle = self.view.viewport().rect()
        top = self.view.indexAt(rectangle.topLeft())
        bottom = self.view.indexAt(rectangle.bottomLeft())
        first = top.row() if top.isValid() else 0
        last = bottom.row() if bottom.isValid() else min(self.proxy.rowCount() - 1,
                                                         first + 30)
        size = self.settings.thumbnail_size
        for row in range(max(0, first - 2), min(self.proxy.rowCount(), last + 6)):
            source = self.proxy.mapToSource(self.proxy.index(row, COL_NAME))
            if not source.isValid():
                continue
            item = self.model.items[source.row()]
            if not item.thumbnail_requested:
                item.thumbnail_requested = True
                self.loaders.request_thumbnail(item.path, size)
                self.loaders.request_info(item.path)

    def _on_info_ready(self, path: str, info) -> None:
        self.model.set_info(path, info)
        if path == self._preview_path:
            item = self.model.item_for_path(path)
            self.preview_panel.info_label.setText(self._info_text(item))

    # -- conversion ---------------------------------------------------------
    def _ensure_output_dir(self) -> str | None:
        settings = self.output_panel.settings()
        folder = settings.output_dir.strip()
        if not folder:
            QMessageBox.warning(self, APP_NAME,
                                "Choose an output folder before converting.")
            self.tabs.setCurrentWidget(self.output_panel)
            return None
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(self, APP_NAME,
                                 f"Cannot use the output folder:\n{exc}")
            return None
        if not os.access(folder, os.W_OK):
            QMessageBox.critical(self, APP_NAME,
                                 "The output folder is not writable.")
            return None
        return folder

    def convert_all(self) -> None:
        if not self.model.items:
            self.status_message.setText("Add some images first")
            return
        pending = [item for item in self.model.items if item.status != Status.COMPLETED]
        if not pending:
            answer = QMessageBox.question(
                self, APP_NAME,
                "Every image has already been converted. Convert them all again?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
            pending = list(self.model.items)
        self._skipped = len(self.model.items) - len(pending)
        self._start_batch([item.path for item in pending])

    def convert_selected(self) -> None:
        paths = self.view.selected_paths()
        if not paths:
            self.status_message.setText("Select at least one image")
            return
        self._skipped = 0
        self._start_batch(paths)

    def convert_paths(self, paths) -> None:
        if paths:
            self._skipped = 0
            self._start_batch(list(paths))

    def _start_batch(self, paths) -> None:
        if self.batch.running:
            QMessageBox.information(self, APP_NAME, "A batch is already running.")
            return
        if not self._ensure_output_dir():
            return
        output = self.output_panel.settings()
        raw = self.raw_panel.settings()
        adjustments = self.edit_panel.adjustments()
        apply_correction = self.edit_panel.apply_enabled()
        root = common_root_of(paths) if output.structure == STRUCTURE_MIRROR else None

        requests = []
        taken: set = set()
        for path in paths:
            item = self.model.item_for_path(path)
            if item is None:
                continue
            item_output = output.copy()
            item_output.format = item.effective_format(output.format)
            destination = resolve_output_path(path, item_output, root, taken)
            taken.add(destination)
            requests.append(ConversionRequest(
                source=path, output=item_output, raw=raw,
                adjustments=adjustments, apply_color_correction=apply_correction,
                common_root=root, destination=destination))
            self.model.set_status(path, Status.WAITING, error="", progress=0)

        if not requests:
            return
        self._converting_paths = [request.source for request in requests]
        self.settings.save_output_settings(output)
        self.settings.save_adjustments(adjustments)
        self.settings.sync()
        self.overall_progress.setValue(0)
        self.status_message.setText(f"Converting {len(requests)} image(s)...")
        self._tick.start()
        self.batch.start(requests, parallel=self.settings.parallel_limit)
        self._update_controls()

    def _on_item_started(self, path: str) -> None:
        self.model.set_status(path, Status.PROCESSING, progress=1)
        self.status_current.setText(os.path.basename(path))

    def _on_item_finished(self, result) -> None:
        if result.success:
            self.model.set_status(result.source, Status.COMPLETED,
                                  error="", output_path=result.output_path,
                                  progress=100, seconds=result.seconds)
        elif (result.error or "").lower().startswith("cancel"):
            self.model.set_status(result.source, Status.CANCELLED,
                                  error=result.error, progress=0)
        else:
            self.model.set_status(result.source, Status.FAILED,
                                  error=result.error, progress=0)
        self._history.append({
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "source": result.source,
            "output": result.output_path or "",
            "format": self.model.item_for_path(result.source).effective_format(
                self.output_panel.settings().format)
            if self.model.item_for_path(result.source) else "",
            "result": "Completed" if result.success else (result.error or "Failed"),
        })
        self._update_queue_summary()

    def _on_batch_progress(self, done: int, total: int) -> None:
        self.overall_progress.setValue(int(done / max(1, total) * 100))
        self.overall_progress.setFormat(f"{done} / {total}  (%p%)")

    def _update_rate_labels(self) -> None:
        if not self.batch.running:
            self.status_rate.setText("")
            return
        speed = self.batch.speed()
        eta = self.batch.eta_seconds()
        parts = []
        if speed:
            parts.append(f"{speed:.1f} files/s")
        if eta is not None:
            parts.append(f"about {self._format_seconds(eta)} left")
        self.status_rate.setText("   ".join(parts))

    @staticmethod
    def _format_seconds(seconds: float) -> str:
        seconds = int(max(0, seconds))
        if seconds < 60:
            return f"{seconds}s"
        minutes, rest = divmod(seconds, 60)
        if minutes < 60:
            return f"{minutes}m {rest:02d}s"
        hours, minutes = divmod(minutes, 60)
        return f"{hours}h {minutes:02d}m"

    def _on_paused_changed(self, paused: bool) -> None:
        self.pause_button.setText("Resume" if paused else "Pause")
        self.pause_action.setText("&Resume" if paused else "&Pause")
        self.status_message.setText("Paused" if paused else "Converting...")

    def _on_batch_finished(self, summary: dict) -> None:
        self._tick.stop()
        self.status_current.setText("")
        self.status_rate.setText("")
        self._update_controls()
        self.settings.save_history(self._history)
        self.settings.sync()
        total = summary["total"]
        message = (
            f"Total images: {total + self._skipped}\n"
            f"Successfully converted: {summary['succeeded']}\n"
            f"Failed: {summary['failed']}\n"
            f"Cancelled: {summary['cancelled']}\n"
            f"Skipped (already converted): {self._skipped}\n"
            f"Total processing time: {self._format_seconds(summary['seconds'])}"
        )
        self.status_message.setText(
            f"Finished: {summary['succeeded']} converted, {summary['failed']} failed, "
            f"{summary['cancelled']} cancelled, {self._skipped} skipped")
        box = QMessageBox(self)
        box.setWindowTitle("Conversion summary")
        box.setIcon(QMessageBox.Warning if summary["failed"] else QMessageBox.Information)
        box.setText("Batch finished.")
        box.setInformativeText(message)
        open_button = box.addButton("Open output folder", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is open_button:
            self.open_output_folder()

    def toggle_pause(self) -> None:
        if self.batch.running:
            self.batch.toggle_pause()

    def cancel_conversion(self) -> None:
        if self.batch.running:
            self.batch.cancel()
            self.status_message.setText("Cancelling...")

    # -- misc ---------------------------------------------------------------
    def open_output_folder(self) -> None:
        folder = self.output_panel.output_dir()
        if folder and not os.path.isdir(folder):
            try:
                os.makedirs(folder, exist_ok=True)
            except OSError:
                pass
        if folder and os.path.isdir(folder):
            open_in_explorer(folder)
        else:
            self.status_message.setText("Choose an output folder first")

    def _open_converted(self, path: str) -> None:
        item = self.model.item_for_path(path)
        if item and item.output_path and os.path.exists(item.output_path):
            open_file(item.output_path)
        else:
            self.status_message.setText("This image has not been converted yet")

    def show_info(self, path: str) -> None:
        item = self.model.item_for_path(path)
        info = item.info if item and item.info else None
        if info is None:
            from ..metadata.reader import read_info
            info = read_info(path)
        InfoDialog(info, self).exec()

    def show_history(self) -> None:
        dialog = HistoryDialog(self._history, self)
        dialog.exec()
        if dialog.cleared:
            self._history = []
            self.settings.save_history([])
            self.settings.sync()

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() == dialog.Accepted:
            dialog.apply()
            self.model.thumbnail_size = self.settings.thumbnail_size
            self.view.configure_columns(self.settings.thumbnail_size)
            for item in self.model.items:
                item.thumbnail_requested = False
                item.thumbnail = None
            clear_caches()
            self.set_theme(self.settings.theme, save=False)
            self.status_message.setText("Settings saved")

    def set_theme(self, theme: str, save: bool = True) -> None:
        from PySide6.QtWidgets import QApplication
        self.theme_name = apply_theme(QApplication.instance(), theme)
        self.model.theme = self.theme_name
        if save:
            self.settings.theme = theme
            self.settings.sync()
        for action in self.theme_group.actions():
            action.setChecked(action.data() == theme)

    def show_about(self) -> None:
        import platform
        try:
            import rawpy
            libraw = ".".join(str(part) for part in rawpy.libraw_version)
        except Exception:
            libraw = "unavailable"
        QMessageBox.about(
            self, f"About {APP_NAME}",
            f"<b>{APP_NAME}</b> {APP_VERSION}<br><br>"
            "Batch image converter and RAW developer.<br><br>"
            f"LibRaw {libraw}<br>"
            f"Python {platform.python_version()}<br><br>"
            "Originals are never modified.")

    def open_log_folder(self) -> None:
        open_in_explorer(str(log_directory()))

    def _update_queue_summary(self) -> None:
        self.queue_summary.setText(self.model.summary_text())

    def _update_controls(self) -> None:
        running = self.batch.running
        has_items = bool(self.model.items)
        has_selection = bool(self.view.selected_paths())
        self.convert_button.setEnabled(has_items and not running)
        self.convert_all_action.setEnabled(has_items and not running)
        self.convert_selected_button.setEnabled(has_selection and not running)
        self.convert_selected_action.setEnabled(has_selection and not running)
        self.pause_button.setEnabled(running)
        self.pause_action.setEnabled(running)
        self.cancel_button.setEnabled(running)
        self.cancel_action.setEnabled(running)
        self.remove_action.setEnabled(has_selection and not running)
        self.clear_action.setEnabled(has_items and not running)
        self.remove_completed_action.setEnabled(has_items and not running)
        self.add_files_action.setEnabled(not running)
        self.add_folder_action.setEnabled(not running)
        self.undo_action.setEnabled(self.edit_panel.undo_button.isEnabled())
        self.redo_action.setEnabled(self.edit_panel.redo_button.isEnabled())

    def closeEvent(self, event):
        if self.batch.running:
            answer = QMessageBox.question(
                self, APP_NAME, "A conversion is still running. Stop it and exit?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.batch.cancel()
            self.batch.wait(5000)
        if self.settings.remember_geometry:
            self.settings.save_geometry(self.saveGeometry())
            self.settings.save_window_state(self.saveState())
        self.settings.save_output_settings(self.output_panel.settings())
        self.settings.save_raw_settings(self.raw_panel.settings())
        self.settings.save_adjustments(self.edit_panel.adjustments())
        self.settings.apply_color_correction = self.edit_panel.apply_enabled()
        self.settings.save_history(self._history)
        self.settings.sync()
        self.loaders.shutdown()
        super().closeEvent(event)

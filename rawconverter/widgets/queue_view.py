"""The queue table: selection, sorting, drag and drop, context menu."""
from __future__ import annotations

import os

from PySide6.QtCore import QItemSelectionModel, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QMenu, QTableView

from ..formats import OUTPUT_FORMATS
from ..queue_item import Status
from .queue_model import (
    COL_FORMAT,
    COL_NAME,
    COL_OUTPUT,
    COL_PROGRESS,
    COL_RESOLUTION,
    COL_SIZE,
    COL_STATUS,
    COL_THUMB,
    PATH_ROLE,
    ProgressDelegate,
)


class QueueView(QTableView):
    """Table of imported images. Everything here works from the keyboard too."""

    filesDropped = Signal(list)
    previewRequested = Signal(str)
    openImageRequested = Signal(str)
    openFolderRequested = Signal(str)
    openConvertedRequested = Signal(str)
    openOutputFolderRequested = Signal()
    convertRequested = Signal(list)
    formatChangeRequested = Signal(list, object)   # paths, format or None
    removeRequested = Signal(list)
    infoRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setAlternatingRowColors(True)
        self.setSortingEnabled(True)
        self.setShowGrid(True)
        self.setWordWrap(False)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setTabKeyNavigation(True)
        self.setAccessibleName("Image queue")
        self.setItemDelegateForColumn(COL_PROGRESS, ProgressDelegate(self))
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(100)
        self.customContextMenuRequested.connect(self._show_menu)
        self.doubleClicked.connect(self._on_double_click)

    # -- geometry -----------------------------------------------------------
    def configure_columns(self, thumbnail_size: int = 64) -> None:
        """Column widths chosen so the whole row fits without scrolling."""
        header = self.horizontalHeader()
        header.setSectionResizeMode(COL_THUMB, QHeaderView.Fixed)
        header.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
        for column in (COL_FORMAT, COL_RESOLUTION, COL_SIZE, COL_STATUS,
                       COL_OUTPUT, COL_PROGRESS):
            header.setSectionResizeMode(column, QHeaderView.Interactive)
        header.setMinimumSectionSize(40)
        self.setColumnWidth(COL_THUMB, thumbnail_size + 8)
        self.setColumnWidth(COL_FORMAT, 80)
        self.setColumnWidth(COL_RESOLUTION, 80)
        self.setColumnWidth(COL_SIZE, 64)
        self.setColumnWidth(COL_STATUS, 88)
        self.setColumnWidth(COL_OUTPUT, 58)
        self.setColumnWidth(COL_PROGRESS, 80)
        self.verticalHeader().setDefaultSectionSize(thumbnail_size + 8)
        self.setIconSize(QSize(thumbnail_size, thumbnail_size))

    # -- selection ----------------------------------------------------------
    def selected_paths(self) -> list:
        rows = self.selectionModel().selectedRows() if self.selectionModel() else []
        return [index.data(PATH_ROLE) for index in rows if index.data(PATH_ROLE)]

    def current_path(self) -> str | None:
        index = self.currentIndex()
        return index.data(PATH_ROLE) if index.isValid() else None

    def select_path(self, path: str) -> None:
        model = self.model()
        if model is None:
            return
        for row in range(model.rowCount()):
            index = model.index(row, COL_NAME)
            if index.data(PATH_ROLE) == path:
                self.selectionModel().setCurrentIndex(
                    index, QItemSelectionModel.ClearAndSelect
                    | QItemSelectionModel.Rows)
                self.scrollTo(index)
                return

    def step_selection(self, offset: int) -> None:
        model = self.model()
        if model is None or not model.rowCount():
            return
        row = self.currentIndex().row() if self.currentIndex().isValid() else -1
        row = max(0, min(model.rowCount() - 1, row + offset))
        index = model.index(row, COL_NAME)
        self.selectionModel().setCurrentIndex(
            index, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
        self.scrollTo(index)

    # -- drag and drop ------------------------------------------------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if not event.mimeData().hasUrls():
            super().dropEvent(event)
            return
        paths = [url.toLocalFile() for url in event.mimeData().urls()
                 if url.isLocalFile()]
        if paths:
            self.filesDropped.emit(paths)
        event.acceptProposedAction()

    # -- interaction --------------------------------------------------------
    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Delete):
            paths = self.selected_paths()
            if paths:
                self.removeRequested.emit(paths)
                return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            path = self.current_path()
            if path:
                self.previewRequested.emit(path)
                return
        super().keyPressEvent(event)

    def _on_double_click(self, index) -> None:
        path = index.data(PATH_ROLE)
        if path:
            self.previewRequested.emit(path)

    def _item_for(self, path: str):
        source = self.model().sourceModel() if hasattr(self.model(), "sourceModel") \
            else self.model()
        return source.item_for_path(path) if source else None

    def _show_menu(self, position) -> None:
        index = self.indexAt(position)
        if index.isValid() and index not in self.selectionModel().selectedIndexes():
            self.selectionModel().setCurrentIndex(
                index, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
        paths = self.selected_paths()
        menu = QMenu(self)
        if not paths:
            menu.addAction("Add files...", lambda: self.filesDropped.emit([]))
            menu.exec(self.viewport().mapToGlobal(position))
            return

        primary = paths[0]
        item = self._item_for(primary)
        many = len(paths) > 1
        completed = item is not None and item.status == Status.COMPLETED

        menu.addAction("Preview", lambda: self.previewRequested.emit(primary))
        menu.addAction("Open image", lambda: self.openImageRequested.emit(primary))
        menu.addAction("Open containing folder",
                       lambda: self.openFolderRequested.emit(primary))
        menu.addSeparator()
        convert_text = f"Convert {len(paths)} selected images" if many \
            else "Convert selected image"
        menu.addAction(convert_text, lambda: self.convertRequested.emit(paths))
        if completed:
            menu.addAction("Convert again", lambda: self.convertRequested.emit(paths))
            menu.addAction("Open converted image",
                           lambda: self.openConvertedRequested.emit(primary))
        menu.addAction("Open output folder", self.openOutputFolderRequested.emit)

        format_menu = menu.addMenu("Change output format")
        format_menu.addAction(
            "Use the default format",
            lambda: self.formatChangeRequested.emit(paths, None))
        format_menu.addSeparator()
        for key, (label, extension) in OUTPUT_FORMATS.items():
            format_menu.addAction(
                f"{label} ({extension})",
                lambda _=False, k=key: self.formatChangeRequested.emit(paths, k))
        if completed:
            reconvert = menu.addMenu("Change format and convert again")
            for key, (label, extension) in OUTPUT_FORMATS.items():
                def handler(_=False, k=key, p=list(paths)):
                    self.formatChangeRequested.emit(p, k)
                    self.convertRequested.emit(p)
                reconvert.addAction(f"{label} ({extension})", handler)

        menu.addSeparator()
        menu.addAction("Show image information",
                       lambda: self.infoRequested.emit(primary))
        menu.addAction("Copy file name",
                       lambda: self._copy(os.path.basename(primary)))
        menu.addAction("Copy file path", lambda: self._copy(primary))
        menu.addSeparator()
        remove_text = f"Remove {len(paths)} from queue" if many \
            else "Remove from queue"
        menu.addAction(remove_text, lambda: self.removeRequested.emit(paths))
        menu.exec(self.viewport().mapToGlobal(position))

    @staticmethod
    def _copy(text: str) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard:
            clipboard.setText(text)

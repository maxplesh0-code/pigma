"""Table model, filter proxy and progress delegate for the image queue."""
from __future__ import annotations

import os

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QPixmap

from .imageutil import pixmap_from_uint8
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionProgressBar

from ..metadata.reader import human_size
from ..queue_item import QueueItem, Status

COL_THUMB, COL_NAME, COL_FORMAT, COL_RESOLUTION, COL_SIZE, COL_STATUS, \
    COL_OUTPUT, COL_PROGRESS = range(8)

HEADERS = ["", "File name", "Format", "Resolution", "Size", "Status",
           "Output", "Progress"]
TOOLTIPS = [
    "Thumbnail",
    "Source file name",
    "Format of the source file",
    "Pixel dimensions",
    "Size of the source file",
    "Conversion status",
    "Output format for this file",
    "Conversion progress",
]

SORT_ROLE = Qt.UserRole + 1
PATH_ROLE = Qt.UserRole + 2

FILTER_ALL = "All files"
FILTER_RAW = "RAW only"
FILTER_STANDARD = "Standard images only"
FILTER_CONVERTED = "Converted"
FILTER_NOT_CONVERTED = "Not converted"
FILTER_FAILED = "Failed"
FILTERS = [FILTER_ALL, FILTER_RAW, FILTER_STANDARD, FILTER_CONVERTED,
           FILTER_NOT_CONVERTED, FILTER_FAILED]


def array_to_pixmap(array) -> QPixmap | None:
    """Convert an HxWx3 uint8 array into a QPixmap."""
    try:
        return pixmap_from_uint8(array)
    except Exception:
        return None


class QueueModel(QAbstractTableModel):
    """Holds the import queue. One row per source file."""

    countChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: list[QueueItem] = []
        self._index_by_path: dict[str, int] = {}
        self.thumbnail_size = 64
        self.default_format = "JPEG"
        self.theme = "light"

    # -- Qt model interface -------------------------------------------------
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent=QModelIndex()) -> int:
        return len(HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation != Qt.Horizontal:
            return None
        if role == Qt.DisplayRole:
            return HEADERS[section]
        if role == Qt.ToolTipRole:
            return TOOLTIPS[section]
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.NoItemFlags
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        item = self.items[index.row()]
        column = index.column()

        if role == PATH_ROLE:
            return item.path

        if role == Qt.DecorationRole and column == COL_THUMB:
            return array_to_pixmap(item.thumbnail)

        if role == Qt.DisplayRole:
            if column == COL_NAME:
                return item.filename
            if column == COL_FORMAT:
                return f"{item.extension} (RAW)" if item.is_raw else item.extension
            if column == COL_RESOLUTION:
                return item.resolution_text
            if column == COL_SIZE:
                return item.size_text
            if column == COL_STATUS:
                return f"{item.status.symbol}  {item.status.value}"
            if column == COL_OUTPUT:
                return item.effective_format(self.default_format)
            return None

        if role == Qt.ToolTipRole:
            lines = [item.path]
            if item.error:
                lines.append(f"Error: {item.error}")
            if item.output_path:
                lines.append(f"Output: {item.output_path}")
            return "\n".join(lines)

        if role == Qt.TextAlignmentRole and column in (COL_SIZE, COL_RESOLUTION):
            return Qt.AlignRight | Qt.AlignVCenter

        if role == Qt.ForegroundRole and column == COL_STATUS:
            from ..ui.theme import status_colour
            return status_colour(self.theme, item.status.value)

        if role == Qt.UserRole and column == COL_PROGRESS:
            return item.progress

        if role == SORT_ROLE:
            if column == COL_NAME:
                return item.filename.lower()
            if column == COL_FORMAT:
                return item.extension
            if column == COL_RESOLUTION:
                width = (item.info.width or 0) if item.info else 0
                height = (item.info.height or 0) if item.info else 0
                return width * height
            if column == COL_SIZE:
                return item.file_size
            if column == COL_STATUS:
                return item.status.value
            if column == COL_OUTPUT:
                return item.effective_format(self.default_format)
            if column == COL_PROGRESS:
                return item.progress
            return item.filename.lower()
        return None

    # -- queue management ---------------------------------------------------
    def _key(self, path: str) -> str:
        return os.path.normcase(os.path.abspath(path))

    def _reindex(self) -> None:
        self._index_by_path = {self._key(i.path): n for n, i in enumerate(self.items)}

    def contains(self, path: str) -> bool:
        return self._key(path) in self._index_by_path

    def add_paths(self, paths) -> int:
        """Add files, skipping anything already queued. Returns how many were added."""
        fresh = []
        seen = set(self._index_by_path)
        for path in paths:
            key = self._key(path)
            if key in seen or not os.path.isfile(path):
                continue
            seen.add(key)
            fresh.append(QueueItem(path=os.path.abspath(path)))
        if not fresh:
            return 0
        first = len(self.items)
        self.beginInsertRows(QModelIndex(), first, first + len(fresh) - 1)
        self.items.extend(fresh)
        self.endInsertRows()
        self._reindex()
        self.countChanged.emit()
        return len(fresh)

    def item_for_path(self, path: str) -> QueueItem | None:
        row = self._index_by_path.get(self._key(path))
        return self.items[row] if row is not None else None

    def row_for_path(self, path: str) -> int:
        return self._index_by_path.get(self._key(path), -1)

    def remove_rows(self, rows) -> None:
        for row in sorted({r for r in rows if 0 <= r < len(self.items)}, reverse=True):
            self.beginRemoveRows(QModelIndex(), row, row)
            del self.items[row]
            self.endRemoveRows()
        self._reindex()
        self.countChanged.emit()

    def remove_by_status(self, statuses) -> int:
        rows = [n for n, item in enumerate(self.items) if item.status in statuses]
        self.remove_rows(rows)
        return len(rows)

    def clear(self) -> None:
        self.beginResetModel()
        self.items = []
        self._index_by_path = {}
        self.endResetModel()
        self.countChanged.emit()

    # -- updates -----------------------------------------------------------
    def _touch(self, row: int, columns=None) -> None:
        if row < 0 or row >= len(self.items):
            return
        if columns is None:
            left, right = 0, len(HEADERS) - 1
        else:
            left, right = min(columns), max(columns)
        self.dataChanged.emit(self.index(row, left), self.index(row, right))

    def set_thumbnail(self, path: str, array) -> None:
        row = self.row_for_path(path)
        if row < 0:
            return
        self.items[row].thumbnail = array
        self._touch(row, [COL_THUMB])

    def set_info(self, path: str, info) -> None:
        row = self.row_for_path(path)
        if row < 0:
            return
        item = self.items[row]
        item.info = info
        item.info_loaded = True
        self._touch(row, [COL_RESOLUTION, COL_SIZE])

    def set_status(self, path: str, status: Status, error: str | None = None,
                   output_path: str | None = None, progress: int | None = None,
                   seconds: float | None = None) -> None:
        row = self.row_for_path(path)
        if row < 0:
            return
        item = self.items[row]
        item.status = status
        if error is not None:
            item.error = error
        if output_path is not None:
            item.output_path = output_path
        if seconds is not None:
            item.seconds = seconds
        if progress is not None:
            item.progress = progress
        elif status == Status.COMPLETED:
            item.progress = 100
        elif status == Status.WAITING:
            item.progress = 0
        self._touch(row, [COL_STATUS, COL_PROGRESS])

    def set_progress(self, path: str, value: int) -> None:
        row = self.row_for_path(path)
        if row < 0:
            return
        self.items[row].progress = int(value)
        self._touch(row, [COL_PROGRESS])

    def set_output_format(self, rows, fmt: str | None) -> None:
        for row in rows:
            if 0 <= row < len(self.items):
                self.items[row].output_format = fmt
                self._touch(row, [COL_OUTPUT])

    def set_default_format(self, fmt: str) -> None:
        self.default_format = fmt
        if self.items:
            self.dataChanged.emit(self.index(0, COL_OUTPUT),
                                  self.index(len(self.items) - 1, COL_OUTPUT))

    def reset_statuses(self, rows=None) -> None:
        targets = range(len(self.items)) if rows is None else rows
        for row in targets:
            if 0 <= row < len(self.items):
                self.items[row].reset()
                self._touch(row, [COL_STATUS, COL_PROGRESS])

    # -- aggregate facts ---------------------------------------------------
    def total_size(self) -> int:
        return sum(item.file_size for item in self.items)

    def counts(self) -> dict:
        result = {status: 0 for status in Status}
        raw = 0
        for item in self.items:
            result[item.status] += 1
            if item.is_raw:
                raw += 1
        result["raw"] = raw
        result["total"] = len(self.items)
        return result

    def summary_text(self) -> str:
        counts = self.counts()
        if not counts["total"]:
            return "No images imported"
        return (f"{counts['total']} images  |  {counts['raw']} RAW  |  "
                f"{human_size(self.total_size())}  |  "
                f"{counts[Status.COMPLETED]} converted  |  "
                f"{counts[Status.FAILED]} failed")


class QueueFilterProxy(QSortFilterProxyModel):
    """Filename search plus a RAW / converted / failed filter."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSortRole(SORT_ROLE)
        self.setDynamicSortFilter(True)
        self._search = ""
        self._filter = FILTER_ALL

    def _refresh(self) -> None:
        self.invalidate()

    def set_search(self, text: str) -> None:
        self._search = (text or "").strip().lower()
        self._refresh()

    def set_filter(self, name: str) -> None:
        self._filter = name if name in FILTERS else FILTER_ALL
        self._refresh()

    def filterAcceptsRow(self, row: int, parent) -> bool:
        model = self.sourceModel()
        if model is None or row >= len(model.items):
            return False
        item = model.items[row]
        if self._search and self._search not in item.filename.lower():
            return False
        if self._filter == FILTER_RAW:
            return item.is_raw
        if self._filter == FILTER_STANDARD:
            return not item.is_raw
        if self._filter == FILTER_CONVERTED:
            return item.status == Status.COMPLETED
        if self._filter == FILTER_NOT_CONVERTED:
            return item.status != Status.COMPLETED
        if self._filter == FILTER_FAILED:
            return item.status == Status.FAILED
        return True


class ProgressDelegate(QStyledItemDelegate):
    """Draws the per file progress bar using the native style."""

    def paint(self, painter, option, index):
        value = index.data(Qt.UserRole)
        if value is None:
            super().paint(painter, option, index)
            return
        bar = QStyleOptionProgressBar()
        bar.rect = option.rect.adjusted(2, 4, -2, -4)
        bar.minimum = 0
        bar.maximum = 100
        bar.progress = int(value)
        bar.text = f"{int(value)}%"
        bar.textVisible = True
        bar.palette = option.palette
        QApplication.style().drawControl(QStyle.CE_ProgressBar, bar, painter)

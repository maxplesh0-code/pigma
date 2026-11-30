"""Conversion history."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

HEADERS = ["When", "Source", "Output", "Format", "Result"]


class HistoryDialog(QDialog):
    """Read only list of everything converted in this and earlier sessions."""

    def __init__(self, entries: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Conversion history")
        self.resize(760, 420)
        self.cleared = False

        self.table = QTableWidget(0, len(HEADERS), self)
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setAccessibleName("Conversion history")
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Stretch)

        rows = list(reversed(entries))
        self.table.setRowCount(len(rows))
        for row, entry in enumerate(rows):
            values = [entry.get("time", ""), entry.get("source", ""),
                      entry.get("output", ""), entry.get("format", ""),
                      entry.get("result", "")]
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                self.table.setItem(row, column, item)

        clear_button = QPushButton("Clear history")
        clear_button.clicked.connect(self._clear)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.addButton(clear_button, QDialogButtonBox.DestructiveRole)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addWidget(buttons)

    def _clear(self) -> None:
        self.cleared = True
        self.table.setRowCount(0)

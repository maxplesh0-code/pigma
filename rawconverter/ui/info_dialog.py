"""Image information dialog. Shows only what the file actually contains."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..metadata.reader import ImageInfo, human_size

_SKIP = {"MakerNote", "UserComment", "ImageDescription"}


def _rows(info: ImageInfo) -> list:
    rows = [
        ("File name", info.filename),
        ("Folder", info.path.rsplit(info.filename, 1)[0].rstrip("\\/")),
        ("Format", f"{info.extension.upper()}{' (RAW)' if info.is_raw else ''}"),
        ("File size", human_size(info.file_size) if info.file_size else None),
        ("Dimensions", info.resolution or None),
        ("Megapixels", f"{info.megapixels} MP" if info.megapixels else None),
        ("Bit depth", f"{info.bit_depth} bit" if info.bit_depth else None),
        ("Camera make", info.camera_make),
        ("Camera model", info.camera_model),
        ("Lens", info.lens),
        ("ISO", str(info.iso) if info.iso else None),
        ("Shutter speed", info.shutter_speed),
        ("Aperture", info.aperture),
        ("Focal length", info.focal_length),
        ("Date captured", info.date_taken),
        ("Colour space", info.color_space),
        ("Orientation", str(info.orientation) if info.orientation else None),
        ("GPS location", info.gps),
    ]
    return [(label, value) for label, value in rows if value]


class InfoDialog(QDialog):
    """Two column key and value view with every EXIF tag that was found."""

    def __init__(self, info: ImageInfo, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Image information - {info.filename}")
        self.resize(560, 620)
        self._info = info

        self.table = QTableWidget(0, 2, self)
        self.table.setHorizontalHeaderLabels(["Property", "Value"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setAccessibleName("Image information")

        self._fill(info)

        copy_button = QPushButton("Copy all")
        copy_button.setToolTip("Copy every property to the clipboard")
        copy_button.clicked.connect(self._copy)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.addButton(copy_button, QDialogButtonBox.ActionRole)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addWidget(buttons)

    def _fill(self, info: ImageInfo) -> None:
        entries = list(_rows(info))
        extra = [(key, value) for key, value in sorted(info.exif.items())
                 if key not in _SKIP and value and len(str(value)) < 300]
        if extra:
            entries.append(("--- EXIF ---", ""))
            entries.extend(extra)
        self.table.setRowCount(len(entries))
        for row, (label, value) in enumerate(entries):
            name = QTableWidgetItem(str(label))
            name.setToolTip(str(label))
            item = QTableWidgetItem(str(value))
            item.setToolTip(str(value))
            item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.table.setItem(row, 0, name)
            self.table.setItem(row, 1, item)

    def _copy(self) -> None:
        lines = []
        for row in range(self.table.rowCount()):
            label = self.table.item(row, 0)
            value = self.table.item(row, 1)
            lines.append(f"{label.text() if label else ''}: "
                         f"{value.text() if value else ''}")
        clipboard = QGuiApplication.clipboard()
        if clipboard:
            clipboard.setText("\n".join(lines))

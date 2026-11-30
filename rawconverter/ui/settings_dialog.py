"""Settings dialog: defaults for new sessions plus appearance and performance."""
from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..formats import OUTPUT_FORMATS
from ..raw_processor.raw_params import (
    COLOR_SPACES,
    DEMOSAIC_ALGORITHMS,
    DEMOSAIC_LABELS,
    WB_LABELS,
    WB_MODES,
)
from ..settings.settings import (
    THEME_LABELS,
    THEMES,
    THUMBNAIL_SIZES,
    AppSettings,
    recommended_workers,
)


class SettingsDialog(QDialog):
    """Edits :class:`AppSettings`. Changes apply when OK is pressed."""

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Settings")
        self.resize(520, 560)

        output = settings.output_settings()
        raw = settings.raw_settings()

        # -- conversion defaults -------------------------------------------
        self.format_combo = QComboBox()
        for key, (label, extension) in OUTPUT_FORMATS.items():
            self.format_combo.addItem(f"{label} ({extension})", key)
        self.format_combo.setCurrentIndex(max(0, self.format_combo.findData(output.format)))
        self.format_combo.setToolTip("Format selected when the application starts")

        self.folder_edit = QLineEdit(output.output_dir)
        self.folder_edit.setToolTip("Folder selected when the application starts")
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(browse)

        self.jpeg_quality = QSpinBox()
        self.jpeg_quality.setRange(1, 100)
        self.jpeg_quality.setValue(output.jpeg_quality)
        self.jpeg_quality.setToolTip("Default JPEG quality")

        self.preserve_exif = QCheckBox("Preserve metadata by default")
        self.preserve_exif.setChecked(output.preserve_exif)
        self.preserve_icc = QCheckBox("Preserve colour profiles by default")
        self.preserve_icc.setChecked(output.preserve_icc)

        conversion = QGroupBox("Conversion defaults")
        conversion_form = QFormLayout(conversion)
        conversion_form.addRow("Output format", self.format_combo)
        conversion_form.addRow("Output folder", folder_row)
        conversion_form.addRow("JPEG quality", self.jpeg_quality)
        conversion_form.addRow(self.preserve_exif)
        conversion_form.addRow(self.preserve_icc)

        # -- RAW defaults ---------------------------------------------------
        self.wb_combo = QComboBox()
        for mode in WB_MODES:
            self.wb_combo.addItem(WB_LABELS[mode], mode)
        self.wb_combo.setCurrentIndex(max(0, self.wb_combo.findData(raw.white_balance)))
        self.demosaic_combo = QComboBox()
        for algorithm in DEMOSAIC_ALGORITHMS:
            self.demosaic_combo.addItem(DEMOSAIC_LABELS[algorithm], algorithm)
        self.demosaic_combo.setCurrentIndex(
            max(0, self.demosaic_combo.findData(raw.demosaic)))
        self.color_space_combo = QComboBox()
        self.color_space_combo.addItems(COLOR_SPACES)
        self.color_space_combo.setCurrentText(raw.color_space)
        self.bit_depth_combo = QComboBox()
        self.bit_depth_combo.addItem("8 bit", 8)
        self.bit_depth_combo.addItem("16 bit", 16)
        self.bit_depth_combo.setCurrentIndex(
            max(0, self.bit_depth_combo.findData(raw.bit_depth)))
        self.apply_correction = QCheckBox("Apply colour correction by default")
        self.apply_correction.setChecked(settings.apply_color_correction)
        self.apply_correction.setToolTip(
            "Off means RAW files convert with their natural development")

        raw_box = QGroupBox("RAW defaults")
        raw_form = QFormLayout(raw_box)
        raw_form.addRow("White balance", self.wb_combo)
        raw_form.addRow("Demosaicing", self.demosaic_combo)
        raw_form.addRow("Colour space", self.color_space_combo)
        raw_form.addRow("Processing depth", self.bit_depth_combo)
        raw_form.addRow(self.apply_correction)

        # -- appearance and performance -------------------------------------
        self.theme_combo = QComboBox()
        for theme in THEMES:
            self.theme_combo.addItem(THEME_LABELS[theme], theme)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(settings.theme)))
        self.thumbnail_combo = QComboBox()
        for size in THUMBNAIL_SIZES:
            self.thumbnail_combo.addItem(f"{size} px", size)
        self.thumbnail_combo.setCurrentIndex(
            max(0, self.thumbnail_combo.findData(settings.thumbnail_size)))
        self.parallel_spin = QSpinBox()
        self.parallel_spin.setRange(1, 32)
        self.parallel_spin.setValue(settings.parallel_limit)
        self.parallel_spin.setToolTip(
            f"Files converted at the same time. {recommended_workers()} suits this machine")
        self.remember_geometry = QCheckBox("Remember window size and position")
        self.remember_geometry.setChecked(settings.remember_geometry)

        appearance = QGroupBox("Appearance and performance")
        appearance_form = QFormLayout(appearance)
        appearance_form.addRow("Theme", self.theme_combo)
        appearance_form.addRow("Thumbnail size", self.thumbnail_combo)
        appearance_form.addRow("Parallel conversions", self.parallel_spin)
        appearance_form.addRow(self.remember_geometry)

        note = QLabel("Settings are stored per user and applied to new sessions.")
        note.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        for widget in (conversion, raw_box, appearance, note):
            layout.addWidget(widget)
        layout.addStretch(1)
        layout.addWidget(buttons)

    def _browse(self) -> None:
        start = self.folder_edit.text() or os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "Choose default output folder",
                                                  start)
        if folder:
            self.folder_edit.setText(folder)

    def apply(self) -> None:
        """Write the dialog's values back into the settings store."""
        output = self.settings.output_settings()
        output.format = self.format_combo.currentData()
        output.output_dir = self.folder_edit.text()
        output.jpeg_quality = int(self.jpeg_quality.value())
        output.preserve_exif = self.preserve_exif.isChecked()
        output.preserve_icc = self.preserve_icc.isChecked()
        self.settings.save_output_settings(output)

        raw = self.settings.raw_settings()
        raw.white_balance = self.wb_combo.currentData()
        raw.demosaic = self.demosaic_combo.currentData()
        raw.color_space = self.color_space_combo.currentText()
        raw.bit_depth = int(self.bit_depth_combo.currentData())
        self.settings.save_raw_settings(raw)

        self.settings.apply_color_correction = self.apply_correction.isChecked()
        self.settings.theme = self.theme_combo.currentData()
        self.settings.thumbnail_size = int(self.thumbnail_combo.currentData())
        self.settings.parallel_limit = int(self.parallel_spin.value())
        self.settings.remember_geometry = self.remember_geometry.isChecked()
        self.settings.sync()

"""Output format, metadata, resizing, naming and destination."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..formats import JPEG_SUBSAMPLING, OUTPUT_FORMATS, TIFF_COMPRESSIONS
from ..image_converter.output_settings import (
    OutputSettings,
    RESIZE_DIMENSIONS,
    RESIZE_LABELS,
    RESIZE_LONG_EDGE,
    RESIZE_MODES,
    RESIZE_NONE,
    RESIZE_PERCENT,
    STRUCTURE_LABELS,
    STRUCTURES,
)


class _QualityRow(QWidget):
    """A slider with a matching spin box, used for every quality control."""

    valueChanged = Signal(int)

    def __init__(self, minimum: int, maximum: int, value: int, tooltip: str,
                 name: str, parent=None):
        super().__init__(parent)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(value)
        self.slider.setToolTip(tooltip)
        self.slider.setAccessibleName(name)
        self.spin = QSpinBox()
        self.spin.setRange(minimum, maximum)
        self.spin.setValue(value)
        self.spin.setToolTip(tooltip)
        self.spin.setAccessibleName(f"{name} value")
        self.spin.setFixedWidth(60)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.slider)
        layout.addWidget(self.spin)
        self.slider.valueChanged.connect(self._sync_spin)
        self.spin.valueChanged.connect(self._sync_slider)

    def _sync_spin(self, value: int) -> None:
        if self.spin.value() != value:
            self.spin.setValue(value)
        self.valueChanged.emit(value)

    def _sync_slider(self, value: int) -> None:
        if self.slider.value() != value:
            self.slider.setValue(value)

    def value(self) -> int:
        return int(self.spin.value())

    def set_value(self, value: int) -> None:
        self.slider.setValue(int(value))
        self.spin.setValue(int(value))


class OutputPanel(QWidget):
    """Everything about the converted file: format, metadata, size, destination."""

    outputSettingsChanged = Signal(object)
    openFolderRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = False

        # -- format ---------------------------------------------------------
        self.format_combo = QComboBox()
        for key, (label, extension) in OUTPUT_FORMATS.items():
            self.format_combo.addItem(f"{label} ({extension})", key)
        self.format_combo.setToolTip("Format every file is converted to")
        self.format_combo.setAccessibleName("Output format")

        self.stack = QStackedWidget()
        self._format_pages: dict[str, int] = {}
        self._build_jpeg_page()
        self._build_png_page()
        self._build_webp_page()
        self._build_avif_page()
        self._build_tiff_page()
        self._build_bmp_page()

        format_box = QGroupBox("Output format")
        format_layout = QVBoxLayout(format_box)
        format_layout.setContentsMargins(6, 4, 6, 6)
        format_layout.addWidget(self.format_combo)
        format_layout.addWidget(self.stack)

        # -- metadata -------------------------------------------------------
        self.preserve_exif = QCheckBox("Preserve EXIF metadata")
        self.preserve_exif.setToolTip("Copy camera and exposure details into the output")
        self.preserve_orientation = QCheckBox("Preserve orientation")
        self.preserve_orientation.setToolTip("Rotate the image as the camera recorded it")
        self.preserve_icc = QCheckBox("Preserve ICC colour profile")
        self.preserve_icc.setToolTip("Embed the colour profile so colours stay correct")
        self.preserve_gps = QCheckBox("Preserve GPS location")
        self.preserve_gps.setToolTip("Keep location data. Off by default for privacy")
        metadata_box = QGroupBox("Metadata")
        metadata_layout = QVBoxLayout(metadata_box)
        metadata_layout.setContentsMargins(6, 4, 6, 6)
        for widget in (self.preserve_exif, self.preserve_orientation,
                       self.preserve_icc, self.preserve_gps):
            metadata_layout.addWidget(widget)

        # -- resize ---------------------------------------------------------
        self.resize_combo = QComboBox()
        for mode in RESIZE_MODES:
            self.resize_combo.addItem(RESIZE_LABELS[mode], mode)
        self.resize_combo.setToolTip("Resize the converted image")
        self.resize_percent = QSpinBox()
        self.resize_percent.setRange(1, 400)
        self.resize_percent.setValue(100)
        self.resize_percent.setSuffix(" %")
        self.resize_width = QSpinBox()
        self.resize_width.setRange(1, 60000)
        self.resize_width.setValue(1920)
        self.resize_width.setSuffix(" px")
        self.resize_height = QSpinBox()
        self.resize_height.setRange(1, 60000)
        self.resize_height.setValue(1080)
        self.resize_height.setSuffix(" px")
        self.resize_long_edge = QSpinBox()
        self.resize_long_edge.setRange(1, 60000)
        self.resize_long_edge.setValue(2048)
        self.resize_long_edge.setSuffix(" px")
        self.keep_aspect = QCheckBox("Maintain aspect ratio")
        self.keep_aspect.setChecked(True)
        self.allow_upscale = QCheckBox("Allow enlarging")
        dimension_row = QWidget()
        dimension_layout = QHBoxLayout(dimension_row)
        dimension_layout.setContentsMargins(0, 0, 0, 0)
        dimension_layout.addWidget(QLabel("W"))
        dimension_layout.addWidget(self.resize_width)
        dimension_layout.addWidget(QLabel("H"))
        dimension_layout.addWidget(self.resize_height)
        self._dimension_row = dimension_row

        resize_box = QGroupBox("Resize")
        resize_form = QFormLayout(resize_box)
        resize_form.setContentsMargins(6, 4, 6, 6)
        resize_form.addRow(self.resize_combo)
        self._percent_label = QLabel("Scale")
        resize_form.addRow(self._percent_label, self.resize_percent)
        self._dimension_label = QLabel("Size")
        resize_form.addRow(self._dimension_label, dimension_row)
        self._long_edge_label = QLabel("Longest edge")
        resize_form.addRow(self._long_edge_label, self.resize_long_edge)
        resize_form.addRow(self.keep_aspect)
        resize_form.addRow(self.allow_upscale)

        # -- naming and destination -----------------------------------------
        self.prefix_edit = QLineEdit()
        self.prefix_edit.setPlaceholderText("none")
        self.prefix_edit.setToolTip("Text added before the original file name")
        self.suffix_edit = QLineEdit()
        self.suffix_edit.setPlaceholderText("none")
        self.suffix_edit.setToolTip("Text added after the original file name")
        naming_box = QGroupBox("File naming")
        naming_form = QFormLayout(naming_box)
        naming_form.setContentsMargins(6, 4, 6, 6)
        naming_form.addRow("Prefix", self.prefix_edit)
        naming_form.addRow("Suffix", self.suffix_edit)
        self.name_example = QLabel()
        self.name_example.setToolTip("Example of the resulting file name")
        naming_form.addRow("Example", self.name_example)

        self.folder_edit = QLineEdit()
        self.folder_edit.setToolTip("Folder converted files are written to")
        self.folder_edit.setAccessibleName("Output folder")
        self.browse_button = QPushButton("Browse...")
        self.browse_button.setToolTip("Choose the output folder")
        self.browse_button.clicked.connect(self._browse)
        self.open_button = QPushButton("Open folder")
        self.open_button.setToolTip("Open the output folder in Explorer")
        self.open_button.clicked.connect(self.openFolderRequested.emit)
        self.structure_combo = QComboBox()
        for structure in STRUCTURES:
            self.structure_combo.addItem(STRUCTURE_LABELS[structure], structure)
        self.structure_combo.setToolTip("How output folders are organised")

        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(self.browse_button)
        folder_row.addWidget(self.open_button)

        destination_box = QGroupBox("Destination")
        destination_layout = QVBoxLayout(destination_box)
        destination_layout.setContentsMargins(6, 4, 6, 6)
        destination_layout.addLayout(folder_row)
        destination_layout.addWidget(self.structure_combo)
        note = QLabel("Existing files are never overwritten and originals are "
                      "never modified.")
        note.setWordWrap(True)
        destination_layout.addWidget(note)

        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        for box in (format_box, metadata_box, resize_box, naming_box, destination_box):
            inner_layout.addWidget(box)
        inner_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(inner)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(scroll)

        self.format_combo.currentIndexChanged.connect(self._on_format_changed)
        self.resize_combo.currentIndexChanged.connect(self._on_resize_mode_changed)
        for widget in (self.preserve_exif, self.preserve_orientation,
                       self.preserve_icc, self.preserve_gps, self.keep_aspect,
                       self.allow_upscale):
            widget.toggled.connect(self._changed)
        for spin in (self.resize_percent, self.resize_width, self.resize_height,
                     self.resize_long_edge):
            spin.valueChanged.connect(self._changed)
        self.prefix_edit.textChanged.connect(self._changed)
        self.suffix_edit.textChanged.connect(self._changed)
        self.folder_edit.textChanged.connect(self._changed)
        self.structure_combo.currentIndexChanged.connect(self._changed)

        self.set_settings(OutputSettings())

    # -- format pages -------------------------------------------------------
    def _add_page(self, key: str, widget: QWidget) -> None:
        self._format_pages[key] = self.stack.addWidget(widget)

    def _build_jpeg_page(self) -> None:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        self.jpeg_quality = _QualityRow(1, 100, 95, "Higher keeps more detail and "
                                        "makes bigger files", "JPEG quality")
        self.jpeg_subsampling = QComboBox()
        self.jpeg_subsampling.addItems(list(JPEG_SUBSAMPLING))
        self.jpeg_subsampling.setCurrentText("4:2:0")
        self.jpeg_subsampling.setToolTip(
            "4:4:4 keeps full colour detail, 4:2:0 makes smaller files")
        self.jpeg_progressive = QCheckBox("Progressive")
        self.jpeg_progressive.setToolTip("Loads in passes, slightly smaller files")
        form.addRow("Quality", self.jpeg_quality)
        form.addRow("Chroma subsampling", self.jpeg_subsampling)
        form.addRow(self.jpeg_progressive)
        self.jpeg_quality.valueChanged.connect(self._changed)
        self.jpeg_subsampling.currentIndexChanged.connect(self._changed)
        self.jpeg_progressive.toggled.connect(self._changed)
        self._add_page("JPEG", page)

    def _build_png_page(self) -> None:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        self.png_compression = _QualityRow(0, 9, 6, "0 is fastest, 9 is smallest",
                                           "PNG compression")
        self.png_alpha = QCheckBox("Preserve transparency")
        self.png_alpha.setChecked(True)
        self.png_bit_depth = QComboBox()
        self.png_bit_depth.addItem("8 bit", 8)
        self.png_bit_depth.addItem("16 bit", 16)
        self.png_bit_depth.setToolTip("16 bit keeps the full depth of RAW development")
        form.addRow("Compression", self.png_compression)
        form.addRow("Bit depth", self.png_bit_depth)
        form.addRow(self.png_alpha)
        self.png_compression.valueChanged.connect(self._changed)
        self.png_alpha.toggled.connect(self._changed)
        self.png_bit_depth.currentIndexChanged.connect(self._changed)
        self._add_page("PNG", page)

    def _build_webp_page(self) -> None:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        self.webp_quality = _QualityRow(1, 100, 90, "Quality of lossy WEBP",
                                        "WEBP quality")
        self.webp_lossless = QCheckBox("Lossless")
        self.webp_lossless.setToolTip("Perfect quality, larger files")
        form.addRow("Quality", self.webp_quality)
        form.addRow(self.webp_lossless)
        self.webp_quality.valueChanged.connect(self._changed)
        self.webp_lossless.toggled.connect(self._on_webp_lossless)
        self._add_page("WEBP", page)

    def _build_avif_page(self) -> None:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        self.avif_quality = _QualityRow(1, 100, 80, "Quality of AVIF compression",
                                        "AVIF quality")
        self.avif_bit_depth = QComboBox()
        for depth in (8, 10, 12):
            self.avif_bit_depth.addItem(f"{depth} bit", depth)
        self.avif_bit_depth.setToolTip("10 and 12 bit hold more tonal range")
        self.avif_lossless = QCheckBox("Lossless")
        form.addRow("Quality", self.avif_quality)
        form.addRow("Bit depth", self.avif_bit_depth)
        form.addRow(self.avif_lossless)
        self.avif_quality.valueChanged.connect(self._changed)
        self.avif_bit_depth.currentIndexChanged.connect(self._changed)
        self.avif_lossless.toggled.connect(self._on_avif_lossless)
        self._add_page("AVIF", page)

    def _build_tiff_page(self) -> None:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        self.tiff_compression = QComboBox()
        self.tiff_compression.addItems(TIFF_COMPRESSIONS)
        self.tiff_compression.setCurrentText("lzw")
        self.tiff_compression.setToolTip(
            "LZW, PackBits and JPEG apply to 8 bit output. 16 bit uses Deflate")
        self.tiff_bit_depth = QComboBox()
        self.tiff_bit_depth.addItem("8 bit", 8)
        self.tiff_bit_depth.addItem("16 bit", 16)
        self.tiff_bit_depth.setToolTip("16 bit preserves the full RAW bit depth")
        form.addRow("Compression", self.tiff_compression)
        form.addRow("Bit depth", self.tiff_bit_depth)
        self.tiff_compression.currentIndexChanged.connect(self._changed)
        self.tiff_bit_depth.currentIndexChanged.connect(self._changed)
        self._add_page("TIFF", page)

    def _build_bmp_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        label = QLabel("BMP is uncompressed 8 bit with no transparency "
                       "and no metadata.")
        label.setWordWrap(True)
        layout.addWidget(label)
        self._add_page("BMP", page)

    # -- state --------------------------------------------------------------
    def settings(self) -> OutputSettings:
        return OutputSettings(
            format=self.format_combo.currentData(),
            jpeg_quality=self.jpeg_quality.value(),
            jpeg_subsampling=self.jpeg_subsampling.currentText(),
            jpeg_progressive=self.jpeg_progressive.isChecked(),
            png_compression=self.png_compression.value(),
            png_preserve_alpha=self.png_alpha.isChecked(),
            png_bit_depth=int(self.png_bit_depth.currentData()),
            webp_quality=self.webp_quality.value(),
            webp_lossless=self.webp_lossless.isChecked(),
            avif_quality=self.avif_quality.value(),
            avif_lossless=self.avif_lossless.isChecked(),
            avif_bit_depth=int(self.avif_bit_depth.currentData()),
            tiff_compression=self.tiff_compression.currentText(),
            tiff_bit_depth=int(self.tiff_bit_depth.currentData()),
            preserve_exif=self.preserve_exif.isChecked(),
            preserve_orientation=self.preserve_orientation.isChecked(),
            preserve_icc=self.preserve_icc.isChecked(),
            preserve_gps=self.preserve_gps.isChecked(),
            resize_mode=self.resize_combo.currentData(),
            resize_percent=float(self.resize_percent.value()),
            resize_width=self.resize_width.value(),
            resize_height=self.resize_height.value(),
            resize_long_edge=self.resize_long_edge.value(),
            keep_aspect_ratio=self.keep_aspect.isChecked(),
            allow_upscale=self.allow_upscale.isChecked(),
            prefix=self.prefix_edit.text(),
            suffix=self.suffix_edit.text(),
            output_dir=self.folder_edit.text(),
            structure=self.structure_combo.currentData(),
            overwrite=False,
        )

    def set_settings(self, settings: OutputSettings) -> None:
        self._loading = True
        self.format_combo.setCurrentIndex(
            max(0, self.format_combo.findData(settings.format)))
        self.jpeg_quality.set_value(settings.jpeg_quality)
        self.jpeg_subsampling.setCurrentText(settings.jpeg_subsampling)
        self.jpeg_progressive.setChecked(settings.jpeg_progressive)
        self.png_compression.set_value(settings.png_compression)
        self.png_alpha.setChecked(settings.png_preserve_alpha)
        self.png_bit_depth.setCurrentIndex(
            max(0, self.png_bit_depth.findData(settings.png_bit_depth)))
        self.webp_quality.set_value(settings.webp_quality)
        self.webp_lossless.setChecked(settings.webp_lossless)
        self.avif_quality.set_value(settings.avif_quality)
        self.avif_lossless.setChecked(settings.avif_lossless)
        self.avif_bit_depth.setCurrentIndex(
            max(0, self.avif_bit_depth.findData(settings.avif_bit_depth)))
        self.tiff_compression.setCurrentText(settings.tiff_compression)
        self.tiff_bit_depth.setCurrentIndex(
            max(0, self.tiff_bit_depth.findData(settings.tiff_bit_depth)))
        self.preserve_exif.setChecked(settings.preserve_exif)
        self.preserve_orientation.setChecked(settings.preserve_orientation)
        self.preserve_icc.setChecked(settings.preserve_icc)
        self.preserve_gps.setChecked(settings.preserve_gps)
        self.resize_combo.setCurrentIndex(
            max(0, self.resize_combo.findData(settings.resize_mode)))
        self.resize_percent.setValue(int(settings.resize_percent))
        self.resize_width.setValue(int(settings.resize_width))
        self.resize_height.setValue(int(settings.resize_height))
        self.resize_long_edge.setValue(int(settings.resize_long_edge))
        self.keep_aspect.setChecked(settings.keep_aspect_ratio)
        self.allow_upscale.setChecked(settings.allow_upscale)
        self.prefix_edit.setText(settings.prefix)
        self.suffix_edit.setText(settings.suffix)
        self.folder_edit.setText(settings.output_dir)
        self.structure_combo.setCurrentIndex(
            max(0, self.structure_combo.findData(settings.structure)))
        self._loading = False
        self._sync_pages()
        self._update_example()

    def output_dir(self) -> str:
        return self.folder_edit.text()

    def set_output_dir(self, path: str) -> None:
        self.folder_edit.setText(path)

    # -- reactions ----------------------------------------------------------
    def _sync_pages(self) -> None:
        key = self.format_combo.currentData()
        self.stack.setCurrentIndex(self._format_pages.get(key, 0))
        mode = self.resize_combo.currentData()
        for widget, visible in (
            (self.resize_percent, mode == RESIZE_PERCENT),
            (self._percent_label, mode == RESIZE_PERCENT),
            (self._dimension_row, mode == RESIZE_DIMENSIONS),
            (self._dimension_label, mode == RESIZE_DIMENSIONS),
            (self.resize_long_edge, mode == RESIZE_LONG_EDGE),
            (self._long_edge_label, mode == RESIZE_LONG_EDGE),
        ):
            widget.setVisible(visible)
        self.keep_aspect.setEnabled(mode == RESIZE_DIMENSIONS)
        self.allow_upscale.setEnabled(mode != RESIZE_NONE)
        self.webp_quality.setEnabled(not self.webp_lossless.isChecked())
        self.avif_quality.setEnabled(not self.avif_lossless.isChecked())

    def _on_format_changed(self, *_args) -> None:
        self._sync_pages()
        self._changed()

    def _on_resize_mode_changed(self, *_args) -> None:
        self._sync_pages()
        self._changed()

    def _on_webp_lossless(self, *_args) -> None:
        self.webp_quality.setEnabled(not self.webp_lossless.isChecked())
        self._changed()

    def _on_avif_lossless(self, *_args) -> None:
        self.avif_quality.setEnabled(not self.avif_lossless.isChecked())
        self._changed()

    def _update_example(self) -> None:
        from ..image_converter.naming import build_name
        self.name_example.setText(build_name("DSC01234.ARW", self.settings()))

    def _changed(self, *_args) -> None:
        if self._loading:
            return
        self._update_example()
        self.outputSettingsChanged.emit(self.settings())

    def _browse(self) -> None:
        start = self.folder_edit.text() or os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "Choose output folder", start)
        if folder:
            self.folder_edit.setText(folder)

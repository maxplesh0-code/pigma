"""RAW development panel."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..raw_processor.raw_params import (
    COLOR_SPACES,
    DEMOSAIC_ALGORITHMS,
    DEMOSAIC_LABELS,
    HIGHLIGHT_LABELS,
    HIGHLIGHT_MODES,
    WB_CUSTOM,
    WB_LABELS,
    WB_MODES,
    RawSettings,
)


def _percent_slider(tooltip: str) -> QSlider:
    slider = QSlider(Qt.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(0)
    slider.setToolTip(tooltip)
    return slider


class RawPanel(QWidget):
    """LibRaw development options with sensible defaults."""

    rawSettingsChanged = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._settings = RawSettings()
        self._loading = False

        self.wb_combo = QComboBox()
        for mode in WB_MODES:
            self.wb_combo.addItem(WB_LABELS[mode], mode)
        self.wb_combo.setToolTip("How the RAW white balance is decided")

        self.wb_red = QDoubleSpinBox()
        self.wb_red.setRange(0.1, 4.0)
        self.wb_red.setSingleStep(0.05)
        self.wb_red.setValue(1.0)
        self.wb_red.setToolTip("Custom red multiplier")
        self.wb_blue = QDoubleSpinBox()
        self.wb_blue.setRange(0.1, 4.0)
        self.wb_blue.setSingleStep(0.05)
        self.wb_blue.setValue(1.0)
        self.wb_blue.setToolTip("Custom blue multiplier")
        custom_row = QHBoxLayout()
        custom_row.addWidget(QLabel("R"))
        custom_row.addWidget(self.wb_red)
        custom_row.addWidget(QLabel("B"))
        custom_row.addWidget(self.wb_blue)
        self.custom_widget = QWidget()
        self.custom_widget.setLayout(custom_row)

        self.exposure = QDoubleSpinBox()
        self.exposure.setRange(-5.0, 5.0)
        self.exposure.setSingleStep(0.25)
        self.exposure.setSuffix(" EV")
        self.exposure.setToolTip("Exposure compensation applied while decoding")

        self.highlight_combo = QComboBox()
        for mode in HIGHLIGHT_MODES:
            self.highlight_combo.addItem(HIGHLIGHT_LABELS[mode], mode)
        self.highlight_combo.setToolTip("How clipped highlights are handled")

        self.highlight_recovery = _percent_slider(
            "Keeps highlights from blowing out when exposure is raised")
        self.shadow_recovery = _percent_slider("Lifts dark areas after demosaicing")
        self.noise_reduction = _percent_slider("Wavelet noise reduction strength")

        self.demosaic_combo = QComboBox()
        for algorithm in DEMOSAIC_ALGORITHMS:
            self.demosaic_combo.addItem(DEMOSAIC_LABELS[algorithm], algorithm)
        self.demosaic_combo.setToolTip("Demosaicing quality. Higher is slower")

        self.color_space_combo = QComboBox()
        self.color_space_combo.addItems(COLOR_SPACES)
        self.color_space_combo.setToolTip("Output colour space of the developed image")

        self.bit_depth_combo = QComboBox()
        self.bit_depth_combo.addItem("8 bit", 8)
        self.bit_depth_combo.addItem("16 bit", 16)
        self.bit_depth_combo.setToolTip(
            "16 bit keeps more tonal detail for editing and TIFF or PNG output")

        self.auto_brighten = QCheckBox("Automatic brightness")
        self.auto_brighten.setToolTip("Let LibRaw choose the overall brightness")
        self.camera_profile = QCheckBox("Use embedded camera profile")
        self.camera_profile.setToolTip(
            "Use the camera's colour matrix when the file provides one")

        self.reset_button = QPushButton("Restore RAW defaults")
        self.reset_button.clicked.connect(self.reset)

        form_box = QGroupBox("RAW development")
        form = QFormLayout(form_box)
        form.setContentsMargins(6, 4, 6, 6)
        form.addRow("White balance", self.wb_combo)
        form.addRow("", self.custom_widget)
        form.addRow("Exposure", self.exposure)
        form.addRow("Highlights", self.highlight_combo)
        form.addRow("Highlight recovery", self.highlight_recovery)
        form.addRow("Shadow recovery", self.shadow_recovery)
        form.addRow("Noise reduction", self.noise_reduction)
        form.addRow("Demosaicing", self.demosaic_combo)
        form.addRow("Colour space", self.color_space_combo)
        form.addRow("Processing depth", self.bit_depth_combo)
        form.addRow(self.auto_brighten)
        form.addRow(self.camera_profile)
        form.addRow(self.reset_button)

        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        inner_layout.addWidget(form_box)
        hint = QLabel("These options apply to RAW files only.")
        hint.setWordWrap(True)
        inner_layout.addWidget(hint)
        inner_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(inner)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(scroll)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        self._debounce.timeout.connect(self._emit)

        self.wb_combo.currentIndexChanged.connect(self._changed)
        self.highlight_combo.currentIndexChanged.connect(self._changed)
        self.demosaic_combo.currentIndexChanged.connect(self._changed)
        self.color_space_combo.currentIndexChanged.connect(self._changed)
        self.bit_depth_combo.currentIndexChanged.connect(self._changed)
        self.exposure.valueChanged.connect(self._changed)
        self.wb_red.valueChanged.connect(self._changed)
        self.wb_blue.valueChanged.connect(self._changed)
        for slider in (self.highlight_recovery, self.shadow_recovery,
                       self.noise_reduction):
            slider.valueChanged.connect(self._changed)
        self.auto_brighten.toggled.connect(self._changed)
        self.camera_profile.toggled.connect(self._changed)

        self.set_settings(RawSettings())

    # -- state --------------------------------------------------------------
    def settings(self) -> RawSettings:
        return RawSettings.from_dict(self._settings.to_dict())

    def set_settings(self, settings: RawSettings) -> None:
        self._loading = True
        self._settings = settings.clamped()
        s = self._settings
        self.wb_combo.setCurrentIndex(max(0, self.wb_combo.findData(s.white_balance)))
        self.wb_red.setValue(s.wb_red)
        self.wb_blue.setValue(s.wb_blue)
        self.exposure.setValue(s.exposure_ev)
        self.highlight_combo.setCurrentIndex(
            max(0, self.highlight_combo.findData(s.highlight_mode)))
        self.highlight_recovery.setValue(int(s.highlight_recovery * 100))
        self.shadow_recovery.setValue(int(s.shadow_recovery * 100))
        self.noise_reduction.setValue(int(s.noise_reduction * 100))
        self.demosaic_combo.setCurrentIndex(
            max(0, self.demosaic_combo.findData(s.demosaic)))
        self.color_space_combo.setCurrentText(s.color_space)
        self.bit_depth_combo.setCurrentIndex(
            max(0, self.bit_depth_combo.findData(s.bit_depth)))
        self.auto_brighten.setChecked(s.auto_brighten)
        self.camera_profile.setChecked(s.use_camera_profile)
        self.custom_widget.setEnabled(s.white_balance == WB_CUSTOM)
        self._loading = False

    def _collect(self) -> RawSettings:
        return RawSettings(
            white_balance=self.wb_combo.currentData(),
            wb_red=self.wb_red.value(),
            wb_blue=self.wb_blue.value(),
            exposure_ev=self.exposure.value(),
            highlight_mode=self.highlight_combo.currentData(),
            highlight_recovery=self.highlight_recovery.value() / 100.0,
            shadow_recovery=self.shadow_recovery.value() / 100.0,
            demosaic=self.demosaic_combo.currentData(),
            color_space=self.color_space_combo.currentText(),
            bit_depth=int(self.bit_depth_combo.currentData()),
            auto_brighten=self.auto_brighten.isChecked(),
            use_camera_profile=self.camera_profile.isChecked(),
            noise_reduction=self.noise_reduction.value() / 100.0,
        ).clamped()

    def _changed(self, *_args) -> None:
        if self._loading:
            return
        self._settings = self._collect()
        self.custom_widget.setEnabled(self._settings.white_balance == WB_CUSTOM)
        self._debounce.start()

    def _emit(self) -> None:
        self.rawSettingsChanged.emit(self.settings())

    def reset(self) -> None:
        self.set_settings(RawSettings())
        self._settings = RawSettings()
        self._emit()

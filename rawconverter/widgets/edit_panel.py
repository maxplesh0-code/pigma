"""Colour correction panel. Editing is optional and always non-destructive."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..color_correction.adjustments import CONTROLS, Adjustments

_FINE = {"exposure", "gamma"}


class SliderRow(QWidget):
    """Label, slider and spin box kept in step with each other."""

    valueChanged = Signal(str, float)

    def __init__(self, name: str, label: str, minimum: float, maximum: float,
                 default: float, tooltip: str, parent=None):
        super().__init__(parent)
        self.name = name
        self.default = float(default)
        self.factor = 100 if name in _FINE else 1

        self.label = QLabel(label)
        self.label.setToolTip(tooltip)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(int(minimum * self.factor), int(maximum * self.factor))
        self.slider.setValue(int(default * self.factor))
        self.slider.setToolTip(tooltip)
        self.slider.setAccessibleName(label)
        self.slider.setPageStep(max(1, int((maximum - minimum) * self.factor / 20)))

        self.spin = QDoubleSpinBox()
        self.spin.setRange(minimum, maximum)
        self.spin.setDecimals(2 if name in _FINE else 0)
        self.spin.setSingleStep(0.1 if name in _FINE else 1.0)
        self.spin.setValue(float(default))
        self.spin.setToolTip(tooltip)
        self.spin.setAccessibleName(f"{label} value")
        self.spin.setFixedWidth(72)
        self.spin.setKeyboardTracking(False)

        self.label.setBuddy(self.slider)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self._updating = False

    def _from_slider(self, raw: int) -> None:
        if self._updating:
            return
        self._updating = True
        value = raw / self.factor
        self.spin.setValue(value)
        self._updating = False
        self.valueChanged.emit(self.name, value)

    def _from_spin(self, value: float) -> None:
        if self._updating:
            return
        self._updating = True
        self.slider.setValue(int(round(value * self.factor)))
        self._updating = False
        self.valueChanged.emit(self.name, float(value))

    def set_value(self, value: float) -> None:
        self._updating = True
        self.slider.setValue(int(round(float(value) * self.factor)))
        self.spin.setValue(float(value))
        self._updating = False

    def value(self) -> float:
        return float(self.spin.value())

    def reset(self) -> None:
        self.set_value(self.default)


class EditPanel(QWidget):
    """Sliders, auto corrections, reset and a full undo history."""

    adjustmentsChanged = Signal(object)      # Adjustments
    applyToggled = Signal(bool)
    autoRequested = Signal(str)              # colour / white_balance / exposure / contrast

    def __init__(self, parent=None):
        super().__init__(parent)
        self._adjustments = Adjustments()
        self._rows: dict[str, SliderRow] = {}
        self._undo: list[Adjustments] = []
        self._redo: list[Adjustments] = []
        self._loading = False

        self.apply_check = QCheckBox("Apply colour correction")
        self.apply_check.setToolTip(
            "When off, files convert straight from the RAW development with no "
            "extra adjustments")
        self.apply_check.toggled.connect(self._on_apply_toggled)

        auto_box = QGroupBox("Automatic")
        auto_grid = QGridLayout(auto_box)
        auto_grid.setContentsMargins(6, 4, 6, 6)
        buttons = [
            ("Auto colour", "colour", "White balance, exposure and contrast together"),
            ("Auto white balance", "white_balance", "Neutralise the colour cast"),
            ("Auto exposure", "exposure", "Aim for a balanced overall brightness"),
            ("Auto contrast", "contrast", "Stretch the tonal range"),
        ]
        for index, (text, key, tip) in enumerate(buttons):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.clicked.connect(lambda _=False, k=key: self.autoRequested.emit(k))
            auto_grid.addWidget(button, index // 2, index % 2)

        slider_box = QGroupBox("Adjustments")
        grid = QGridLayout(slider_box)
        grid.setContentsMargins(6, 4, 6, 6)
        grid.setVerticalSpacing(3)
        for row, (name, label, minimum, maximum, default, tooltip) in enumerate(CONTROLS):
            widget = SliderRow(name, label, minimum, maximum, default, tooltip)
            widget.valueChanged.connect(self._on_value_changed)
            self._rows[name] = widget
            grid.addWidget(widget.label, row, 0)
            grid.addWidget(widget.slider, row, 1)
            grid.addWidget(widget.spin, row, 2)
        grid.setColumnStretch(1, 1)

        self.undo_button = QPushButton("Undo")
        self.undo_button.setToolTip("Undo the last adjustment (Ctrl+Z)")
        self.undo_button.clicked.connect(self.undo)
        self.redo_button = QPushButton("Redo")
        self.redo_button.setToolTip("Redo the last undone adjustment (Ctrl+Y)")
        self.redo_button.clicked.connect(self.redo)
        self.reset_button = QPushButton("Reset all")
        self.reset_button.setToolTip("Return every adjustment to neutral")
        self.reset_button.clicked.connect(self.reset_all)

        actions = QHBoxLayout()
        actions.addWidget(self.undo_button)
        actions.addWidget(self.redo_button)
        actions.addWidget(self.reset_button)
        actions.addStretch(1)

        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        inner_layout.addWidget(self.apply_check)
        inner_layout.addWidget(auto_box)
        inner_layout.addWidget(slider_box)
        inner_layout.addLayout(actions)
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
        self._debounce.setInterval(160)
        self._debounce.timeout.connect(self._emit_changed)
        self._update_buttons()

    # -- state --------------------------------------------------------------
    def adjustments(self) -> Adjustments:
        return self._adjustments.copy()

    def apply_enabled(self) -> bool:
        return self.apply_check.isChecked()

    def set_apply_enabled(self, enabled: bool) -> None:
        self.apply_check.setChecked(bool(enabled))

    def set_adjustments(self, adjustments: Adjustments, push_undo: bool = True) -> None:
        if push_undo:
            self._push_undo()
        self._adjustments = adjustments.copy()
        self._loading = True
        for name, row in self._rows.items():
            row.set_value(getattr(self._adjustments, name))
        self._loading = False
        self._update_buttons()
        self._emit_changed()

    def _on_value_changed(self, name: str, value: float) -> None:
        if self._loading:
            return
        if not self._undo or self._undo[-1].to_dict() != self._adjustments.to_dict():
            self._push_undo()
        setattr(self._adjustments, name, float(value))
        self._redo.clear()
        self._update_buttons()
        self._debounce.start()

    def _on_apply_toggled(self, enabled: bool) -> None:
        self.applyToggled.emit(bool(enabled))

    def _emit_changed(self) -> None:
        self.adjustmentsChanged.emit(self._adjustments.copy())

    # -- history ------------------------------------------------------------
    def _push_undo(self) -> None:
        self._undo.append(self._adjustments.copy())
        del self._undo[:-60]

    def undo(self) -> None:
        if not self._undo:
            return
        self._redo.append(self._adjustments.copy())
        previous = self._undo.pop()
        self.set_adjustments(previous, push_undo=False)

    def redo(self) -> None:
        if not self._redo:
            return
        self._undo.append(self._adjustments.copy())
        nxt = self._redo.pop()
        self.set_adjustments(nxt, push_undo=False)

    def reset_all(self) -> None:
        fresh = Adjustments()
        if fresh.to_dict() == self._adjustments.to_dict():
            return
        self.set_adjustments(fresh)

    def _update_buttons(self) -> None:
        self.undo_button.setEnabled(bool(self._undo))
        self.redo_button.setEnabled(bool(self._redo))
        self.reset_button.setEnabled(not self._adjustments.is_neutral())

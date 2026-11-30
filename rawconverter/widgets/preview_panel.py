"""Preview panel: zoom, fit, actual size, before and after, side by side."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .imageutil import pixmap_from_float

GAP = 12
ZOOM_STEPS = [0.05, 0.08, 0.12, 0.17, 0.25, 0.33, 0.5, 0.67, 1.0,
              1.5, 2.0, 3.0, 4.0, 6.0, 8.0]


class PreviewView(QGraphicsView):
    """Scroll and zoom with the mouse wheel; drag to pan."""

    zoomStep = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.SmoothPixmapTransform | QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setAlignment(Qt.AlignCenter)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName("Image preview")

    def wheelEvent(self, event):
        """The wheel zooms, which is what people expect from an image viewer."""
        steps = event.angleDelta().y()
        if steps:
            self.zoomStep.emit(1 if steps > 0 else -1)
        event.accept()


class PreviewPanel(QWidget):
    """Shows the developed image, optionally beside the unedited version."""

    previousRequested = Signal()
    nextRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._original: np.ndarray | None = None
        self._edited: np.ndarray | None = None
        self._zoom = 1.0
        self._fit = True
        self._path = ""
        self._info_text = ""

        self.view = PreviewView(self)
        self.view.zoomStep.connect(self._on_zoom_step)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(4)

        self.previous_button = self._tool("<", "Previous image (Page Up)",
                                          self.previousRequested.emit)
        self.next_button = self._tool(">", "Next image (Page Down)",
                                      self.nextRequested.emit)
        self.zoom_out_button = self._tool("-", "Zoom out (Ctrl+-)",
                                          lambda: self._on_zoom_step(-1))
        self.zoom_in_button = self._tool("+", "Zoom in (Ctrl++)",
                                         lambda: self._on_zoom_step(1))
        self.fit_button = self._tool("Fit", "Fit the image to the window (Ctrl+0)",
                                     self.fit_to_window)
        self.actual_button = self._tool("1:1", "Show at actual size (Ctrl+1)",
                                        self.actual_size)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(48)
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_label.setToolTip("Current zoom level")

        self.original_check = QCheckBox("Show original")
        self.original_check.setToolTip("Show the image before colour correction")
        # toggled() passes a bool, which must not land in _redraw's keep_view
        self.original_check.toggled.connect(lambda _checked: self._on_mode_toggled())
        self.compare_check = QCheckBox("Side by side")
        self.compare_check.setToolTip("Original on the left, edited on the right")
        self.compare_check.toggled.connect(lambda _checked: self._on_mode_toggled())

        for widget in (self.previous_button, self.next_button, self.zoom_out_button,
                       self.zoom_in_button, self.zoom_label, self.fit_button,
                       self.actual_button):
            bar.addWidget(widget)
        bar.addSpacing(8)
        bar.addWidget(self.original_check)
        bar.addWidget(self.compare_check)
        bar.addStretch(1)

        self.info_label = QLabel("No image selected")
        self.info_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info_label.setWordWrap(True)
        self.info_label.setToolTip("Dimensions and camera details of the selected image")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)
        layout.addLayout(bar)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.info_label)

        QShortcut(QKeySequence("Ctrl+0"), self, self.fit_to_window)
        QShortcut(QKeySequence("Ctrl+1"), self, self.actual_size)
        QShortcut(QKeySequence.ZoomIn, self, lambda: self._on_zoom_step(1))
        QShortcut(QKeySequence.ZoomOut, self, lambda: self._on_zoom_step(-1))

    def _tool(self, text: str, tip: str, slot) -> QToolButton:
        button = QToolButton(self)
        button.setText(text)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.clicked.connect(slot)
        return button

    def _on_mode_toggled(self) -> None:
        """Switching between single, original and side by side refits the view."""
        self._fit = True
        self._redraw()

    # -- content ------------------------------------------------------------
    def clear(self) -> None:
        self._original = self._edited = None
        self._path = ""
        self.view.scene().clear()
        self.info_label.setText("No image selected")

    def show_message(self, text: str) -> None:
        """Replace the image with a short message, such as while developing."""
        scene = self.view.scene()
        scene.clear()
        item = QGraphicsSimpleTextItem(text)
        item.setBrush(self.palette().windowText())
        scene.addItem(item)
        # The scene owns the rectangle: setting it on the view would stop the
        # view tracking the scene and every later fit would use this size.
        scene.setSceneRect(item.boundingRect())
        self.view.resetTransform()
        self._zoom = 1.0
        self._fit = True

    def set_images(self, path: str, original: np.ndarray | None,
                   edited: np.ndarray | None, info_text: str = "") -> None:
        self._path = path
        self._original = original
        self._edited = edited if edited is not None else original
        self._info_text = info_text
        self.info_label.setText(info_text or path)
        self._fit = True
        self._redraw()

    def set_edited(self, edited: np.ndarray | None) -> None:
        """Replace only the edited version, keeping zoom and scroll position."""
        self._edited = edited if edited is not None else self._original
        self._redraw(keep_view=True)

    def has_image(self) -> bool:
        return self._edited is not None

    # -- drawing ------------------------------------------------------------
    def _redraw(self, keep_view: bool = False) -> None:
        scene = self.view.scene()
        if self._edited is None and self._original is None:
            scene.clear()
            return
        horizontal = self.view.horizontalScrollBar().value()
        vertical = self.view.verticalScrollBar().value()
        scene.clear()

        side_by_side = self.compare_check.isChecked() and self._original is not None
        show_original = self.original_check.isChecked() and self._original is not None

        if side_by_side:
            left = pixmap_from_float(self._original)
            right = pixmap_from_float(self._edited)
            left_item = scene.addPixmap(left)
            right_item = scene.addPixmap(right)
            right_item.setOffset(left.width() + GAP, 0)
            width = left.width() + GAP + right.width()
            height = max(left.height(), right.height())
            scene.setSceneRect(QRectF(0, 0, width, height))
        else:
            array = self._original if show_original else self._edited
            pixmap = pixmap_from_float(array)
            scene.addPixmap(pixmap)
            scene.setSceneRect(QRectF(0, 0, pixmap.width(), pixmap.height()))

        if self._fit and not keep_view:
            self.fit_to_window()
        else:
            self._apply_zoom()
            if keep_view:
                self.view.horizontalScrollBar().setValue(horizontal)
                self.view.verticalScrollBar().setValue(vertical)

    def _apply_zoom(self) -> None:
        self.view.resetTransform()
        self.view.scale(self._zoom, self._zoom)
        self.zoom_label.setText(f"{self._zoom * 100:.0f}%")

    def fit_to_window(self) -> None:
        rect = self.view.scene().sceneRect()
        if rect.isEmpty():
            return
        self._fit = True
        self.view.fitInView(rect, Qt.KeepAspectRatio)
        self._zoom = self.view.transform().m11() or 1.0
        self.zoom_label.setText(f"{self._zoom * 100:.0f}%")

    def actual_size(self) -> None:
        self._fit = False
        self._zoom = 1.0
        self._apply_zoom()

    def _on_zoom_step(self, direction: int) -> None:
        if not self.view.scene().items():
            return
        self._fit = False
        current = self._zoom
        if direction > 0:
            nxt = next((z for z in ZOOM_STEPS if z > current * 1.001), ZOOM_STEPS[-1])
        else:
            nxt = next((z for z in reversed(ZOOM_STEPS) if z < current * 0.999),
                       ZOOM_STEPS[0])
        self._zoom = nxt
        self._apply_zoom()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fit:
            self.fit_to_window()

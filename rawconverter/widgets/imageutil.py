"""Numpy array to Qt image helpers."""
from __future__ import annotations

import numpy as np
from PySide6.QtGui import QImage, QPixmap


def qimage_from_uint8(array: np.ndarray) -> QImage | None:
    if array is None or array.ndim != 3:
        return None
    array = np.ascontiguousarray(array)
    height, width, channels = array.shape
    if channels == 4:
        image = QImage(array.tobytes(), width, height, width * 4,
                       QImage.Format_RGBA8888)
    elif channels == 3:
        image = QImage(array.tobytes(), width, height, width * 3,
                       QImage.Format_RGB888)
    else:
        return None
    return image.copy()


def qimage_from_float(array: np.ndarray) -> QImage | None:
    """Convert a float32 0..1 image (RGB or RGBA) into a QImage."""
    if array is None:
        return None
    data = np.clip(np.asarray(array, dtype=np.float32), 0.0, 1.0)
    return qimage_from_uint8((data * 255.0 + 0.5).astype(np.uint8))


def pixmap_from_float(array: np.ndarray) -> QPixmap | None:
    image = qimage_from_float(array)
    return QPixmap.fromImage(image) if image is not None else None


def pixmap_from_uint8(array: np.ndarray) -> QPixmap | None:
    image = qimage_from_uint8(array)
    return QPixmap.fromImage(image) if image is not None else None

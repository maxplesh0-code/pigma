"""Resizing of float32 image arrays."""
from __future__ import annotations

import numpy as np

from .output_settings import (
    OutputSettings,
    RESIZE_DIMENSIONS,
    RESIZE_LONG_EDGE,
    RESIZE_NONE,
    RESIZE_PERCENT,
)


def target_size(width: int, height: int, settings: OutputSettings) -> tuple[int, int]:
    """Output pixel size for a source of ``width`` x ``height``."""
    mode = settings.resize_mode
    if mode == RESIZE_NONE or width <= 0 or height <= 0:
        return width, height

    if mode == RESIZE_PERCENT:
        factor = max(1.0, float(settings.resize_percent)) / 100.0
        new_width, new_height = width * factor, height * factor
    elif mode == RESIZE_LONG_EDGE:
        edge = max(1, int(settings.resize_long_edge))
        factor = edge / float(max(width, height))
        new_width, new_height = width * factor, height * factor
    elif mode == RESIZE_DIMENSIONS:
        box_width = max(1, int(settings.resize_width))
        box_height = max(1, int(settings.resize_height))
        if settings.keep_aspect_ratio:
            factor = min(box_width / float(width), box_height / float(height))
            new_width, new_height = width * factor, height * factor
        else:
            new_width, new_height = box_width, box_height
    else:
        return width, height

    if not settings.allow_upscale and (new_width > width or new_height > height):
        return width, height
    return max(1, int(round(new_width))), max(1, int(round(new_height)))


def resize_array(array: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """High quality Lanczos resize that keeps full float precision."""
    from PIL import Image

    width, height = size
    if array.shape[1] == width and array.shape[0] == height:
        return array
    channels = [
        np.asarray(
            Image.fromarray(array[:, :, c].astype(np.float32), mode="F")
            .resize((width, height), Image.LANCZOS),
            dtype=np.float32,
        )
        for c in range(array.shape[2])
    ]
    return np.clip(np.stack(channels, axis=2), 0.0, 1.0)


def resize_for_output(array: np.ndarray, settings: OutputSettings) -> np.ndarray:
    height, width = array.shape[0], array.shape[1]
    size = target_size(width, height, settings)
    if size == (width, height):
        return array
    return resize_array(array, size)


def fit_within(array: np.ndarray, maximum: int) -> np.ndarray:
    """Downscale so the longest edge is at most ``maximum`` pixels."""
    height, width = array.shape[0], array.shape[1]
    longest = max(width, height)
    if longest <= maximum:
        return array
    factor = maximum / float(longest)
    return resize_array(array, (max(1, int(width * factor)), max(1, int(height * factor))))

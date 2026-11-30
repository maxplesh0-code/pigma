"""Thumbnail and preview generation with a bounded memory cache."""
from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict

import numpy as np

from ..formats import is_raw
from ..image_converter.loader import ImageLoadError, load_image
from ..image_converter.resize import fit_within
from ..raw_processor.decoder import embedded_thumbnail
from ..raw_processor.raw_params import RawSettings

log = logging.getLogger(__name__)

#: Previews are generated at most this wide or tall, keeping memory predictable.
PREVIEW_MAX_EDGE = 1600


class LruCache:
    """Small thread safe LRU keyed by arbitrary hashables."""

    def __init__(self, capacity: int = 48):
        self.capacity = max(1, capacity)
        self._items: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            if key not in self._items:
                return None
            self._items.move_to_end(key)
            return self._items[key]

    def put(self, key, value) -> None:
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self.capacity:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


_thumbnails = LruCache(600)
_previews = LruCache(6)


def _stamp(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _raw_key(raw_settings: RawSettings | None) -> tuple:
    if raw_settings is None:
        return ()
    return tuple(sorted(raw_settings.clamped().to_dict().items()))


def clear_caches() -> None:
    _thumbnails.clear()
    _previews.clear()


def thumbnail(path: str, size: int = 96) -> np.ndarray | None:
    """Small RGB uint8 array for the file list. Fast path first."""
    key = (os.path.abspath(path), _stamp(path), int(size))
    cached = _thumbnails.get(key)
    if cached is not None:
        return cached

    array = None
    try:
        if is_raw(path):
            image = embedded_thumbnail(path)
            if image is not None:
                image.thumbnail((size, size))
                array = np.asarray(image.convert("RGB"), dtype=np.uint8)
            else:
                loaded = load_image(path, RawSettings(bit_depth=8, demosaic="linear"),
                                    half_size=True)
                small = fit_within(loaded.image, size)
                array = (np.clip(small[:, :, :3], 0, 1) * 255).astype(np.uint8)
        else:
            from PIL import Image, ImageOps
            with Image.open(path) as image:
                image.draft("RGB", (size * 2, size * 2))
                try:
                    image = ImageOps.exif_transpose(image)
                except Exception:
                    pass
                image = image.convert("RGB")
                image.thumbnail((size, size), Image.LANCZOS)
                array = np.asarray(image, dtype=np.uint8)
    except (ImageLoadError, OSError, ValueError) as exc:
        log.debug("No thumbnail for %s: %s", path, exc)
        return None
    except Exception as exc:
        log.debug("Thumbnail failed for %s: %s", path, exc)
        return None

    if array is not None:
        _thumbnails.put(key, array)
    return array


def preview(path: str, raw_settings: RawSettings | None = None,
            max_edge: int = PREVIEW_MAX_EDGE,
            preserve_orientation: bool = True) -> np.ndarray:
    """Developed image for the preview panel, float32 0..1, size limited.

    RAW files are developed with LibRaw, never taken from the embedded JPEG,
    so what the preview shows is what conversion will produce.
    """
    key = (os.path.abspath(path), _stamp(path), int(max_edge),
           bool(preserve_orientation), _raw_key(raw_settings))
    cached = _previews.get(key)
    if cached is not None:
        return cached

    loaded = load_image(path, raw_settings, preserve_orientation=preserve_orientation)
    image = fit_within(loaded.image, max_edge)
    _previews.put(key, image)
    return image

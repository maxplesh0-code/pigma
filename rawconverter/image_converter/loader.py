"""Loading any supported source image into a float32 RGB array."""
from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from ..formats import is_raw
from ..raw_processor.decoder import RawDecodeError, decode
from ..raw_processor.raw_params import RawSettings

log = logging.getLogger(__name__)


class ImageLoadError(RuntimeError):
    """Raised when a source file cannot be read as an image."""


@dataclass
class LoadedImage:
    image: np.ndarray            # float32, 0..1, HxWx3 or HxWx4
    source_bit_depth: int = 8
    icc_profile: bytes | None = None
    exif_bytes: bytes | None = None
    from_raw: bool = False
    frames: int = 1


_MAX_SCALE = {np.dtype("uint8"): 255.0, np.dtype("uint16"): 65535.0,
              np.dtype("int32"): 2147483647.0}


def _pil_to_array(image) -> tuple[np.ndarray, int]:
    from PIL import Image

    if image.mode in ("P", "PA"):
        image = image.convert("RGBA" if "A" in image.mode else "RGB")
    if image.mode == "1":
        image = image.convert("L")
    if image.mode in ("I;16", "I;16B", "I;16L", "I"):
        array = np.asarray(image).astype(np.float32)
        maximum = 65535.0 if array.max() > 255 else 255.0
        array = np.clip(array / maximum, 0.0, 1.0)
        return np.repeat(array[:, :, None], 3, axis=2), 16
    if image.mode == "F":
        array = np.asarray(image, dtype=np.float32)
        top = float(array.max()) or 1.0
        array = np.clip(array / top, 0.0, 1.0)
        return np.repeat(array[:, :, None], 3, axis=2), 16
    if image.mode == "L":
        image = image.convert("RGB")
    if image.mode == "LA":
        image = image.convert("RGBA")
    if image.mode == "CMYK":
        image = image.convert("RGB")
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGB")

    array = np.asarray(image)
    scale = _MAX_SCALE.get(array.dtype, 255.0)
    depth = 16 if array.dtype == np.dtype("uint16") else 8
    return np.clip(array.astype(np.float32) / scale, 0.0, 1.0), depth


def load_standard(path: str, preserve_orientation: bool = True) -> LoadedImage:
    from PIL import Image, ImageOps

    try:
        with Image.open(path) as image:
            frames = getattr(image, "n_frames", 1)
            icc = image.info.get("icc_profile")
            exif_bytes = image.info.get("exif")
            if frames and frames > 1:
                image.seek(0)
            if preserve_orientation:
                try:
                    image = ImageOps.exif_transpose(image)
                except Exception:
                    pass
            array, depth = _pil_to_array(image)
    except ImageLoadError:
        raise
    except Exception as exc:
        raise ImageLoadError(f"Cannot read image: {exc}") from exc
    return LoadedImage(image=array, source_bit_depth=depth, icc_profile=icc,
                       exif_bytes=exif_bytes, from_raw=False, frames=int(frames or 1))


def load_raw(path: str, raw_settings: RawSettings | None = None,
             half_size: bool = False) -> LoadedImage:
    try:
        decoded = decode(path, raw_settings, half_size=half_size)
    except RawDecodeError as exc:
        raise ImageLoadError(str(exc)) from exc
    return LoadedImage(image=decoded.image, source_bit_depth=decoded.bit_depth,
                       icc_profile=None, exif_bytes=None, from_raw=True)


def load_image(path: str, raw_settings: RawSettings | None = None,
               preserve_orientation: bool = True,
               half_size: bool = False) -> LoadedImage:
    """Load a RAW or standard image as float32 RGB(A) in 0..1."""
    if is_raw(path):
        return load_raw(path, raw_settings, half_size=half_size)
    return load_standard(path, preserve_orientation=preserve_orientation)

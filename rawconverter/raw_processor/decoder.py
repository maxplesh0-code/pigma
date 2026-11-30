"""RAW decoding through LibRaw (rawpy)."""
from __future__ import annotations

import io
import logging
from dataclasses import dataclass

import numpy as np

from .raw_params import RawSettings

log = logging.getLogger(__name__)

_DEMOSAIC_MAP = {
    "linear": "LINEAR",
    "vng": "VNG",
    "ppg": "PPG",
    "ahd": "AHD",
    "dcb": "DCB",
    "dht": "DHT",
    "aahd": "AAHD",
}
_COLOR_SPACE_MAP = {
    "Raw": "raw",
    "sRGB": "sRGB",
    "Adobe RGB": "Adobe",
    "Wide Gamut RGB": "Wide",
    "ProPhoto RGB": "ProPhoto",
    "XYZ": "XYZ",
}
_HIGHLIGHT_MAP = {
    "clip": "Clip",
    "unclip": "Ignore",
    "blend": "Blend",
    "rebuild": "ReconstructDefault",
}


def _color_space(name: str):
    rawpy = _rawpy()
    return getattr(rawpy.ColorSpace, _COLOR_SPACE_MAP.get(name, "sRGB"), rawpy.ColorSpace.sRGB)


def _highlight_mode(name: str):
    rawpy = _rawpy()
    return getattr(rawpy.HighlightMode, _HIGHLIGHT_MAP.get(name, "Clip"), rawpy.HighlightMode.Clip)


class RawDecodeError(RuntimeError):
    """Raised when LibRaw cannot decode a file."""


@dataclass
class DecodedRaw:
    """Linear-light-agnostic RGB image, float32 in 0..1, plus source facts."""

    image: np.ndarray
    bit_depth: int
    color_space: str
    camera_white_balance: tuple | None = None


def _rawpy():
    try:
        import rawpy
    except Exception as exc:  # pragma: no cover - import guard
        raise RawDecodeError(f"RAW support is unavailable: {exc}") from exc
    return rawpy


def demosaic_algorithm(name: str):
    rawpy = _rawpy()
    attr = _DEMOSAIC_MAP.get(name, "AHD")
    algo = getattr(rawpy.DemosaicAlgorithm, attr, rawpy.DemosaicAlgorithm.AHD)
    try:
        if not algo.isSupported:
            return rawpy.DemosaicAlgorithm.AHD
    except Exception:
        pass
    return algo


def build_params(settings: RawSettings):
    """Translate :class:`RawSettings` into ``rawpy.Params``."""
    rawpy = _rawpy()
    s = settings.clamped()
    kwargs = dict(
        demosaic_algorithm=demosaic_algorithm(s.demosaic),
        output_bps=s.bit_depth,
        output_color=_color_space(s.color_space),
        use_camera_wb=(s.white_balance == "camera"),
        use_auto_wb=(s.white_balance == "auto"),
        no_auto_bright=not s.auto_brighten,
        highlight_mode=_highlight_mode(s.highlight_mode),
        gamma=(2.222, 4.5),
    )
    if s.white_balance == "custom":
        kwargs["user_wb"] = [s.wb_red, 1.0, s.wb_blue, 1.0]
    if abs(s.exposure_ev) > 1e-6:
        shift = float(2.0 ** s.exposure_ev)
        kwargs["exp_shift"] = max(0.25, min(8.0, shift))
        kwargs["exp_preserve_highlights"] = float(s.highlight_recovery)
    if s.noise_reduction > 0:
        kwargs["noise_thr"] = 25.0 + 475.0 * s.noise_reduction
    if not s.use_camera_profile:
        kwargs["use_camera_matrix"] = False
    return rawpy.Params(**kwargs)


def _apply_shadow_recovery(image: np.ndarray, amount: float) -> np.ndarray:
    """Lift dark tones without touching highlights."""
    if amount <= 0:
        return image
    amount = float(min(1.0, amount))
    lifted = np.power(image, 1.0 / (1.0 + amount))
    mask = np.clip(1.0 - image * 2.0, 0.0, 1.0) ** 1.5
    return np.clip(image * (1.0 - mask) + lifted * mask, 0.0, 1.0)


def decode(path: str, settings: RawSettings | None = None,
           half_size: bool = False) -> DecodedRaw:
    """Develop a RAW file into an RGB array, float32 in 0..1."""
    rawpy = _rawpy()
    s = (settings or RawSettings()).clamped()
    params = build_params(s)
    if half_size:
        params.half_size = True
    try:
        with rawpy.imread(path) as raw:
            camera_wb = None
            try:
                camera_wb = tuple(float(x) for x in raw.camera_whitebalance)
            except Exception:
                pass
            rgb = raw.postprocess(params)
    except RawDecodeError:
        raise
    except Exception as exc:
        raise RawDecodeError(f"LibRaw could not decode this file: {exc}") from exc

    if rgb is None or rgb.size == 0:
        raise RawDecodeError("LibRaw returned an empty image")

    maximum = 65535.0 if rgb.dtype == np.uint16 else 255.0
    image = rgb.astype(np.float32) / maximum
    image = _apply_shadow_recovery(image, s.shadow_recovery)
    return DecodedRaw(
        image=image,
        bit_depth=s.bit_depth,
        color_space=s.color_space,
        camera_white_balance=camera_wb,
    )


def embedded_thumbnail(path: str):
    """Return the camera's embedded preview as a PIL image, or ``None``."""
    rawpy = _rawpy()
    try:
        from PIL import Image
        with rawpy.imread(path) as raw:
            thumb = raw.extract_thumb()
        if thumb.format == rawpy.ThumbFormat.JPEG:
            return Image.open(io.BytesIO(thumb.data)).convert("RGB")
        if thumb.format == rawpy.ThumbFormat.BITMAP:
            return Image.fromarray(thumb.data)
    except Exception as exc:
        log.debug("No embedded thumbnail in %s: %s", path, exc)
    return None


def raw_dimensions(path: str) -> tuple[int, int] | None:
    """Full output size of a RAW file without developing it."""
    rawpy = _rawpy()
    try:
        with rawpy.imread(path) as raw:
            sizes = raw.sizes
            return int(sizes.width), int(sizes.height)
    except Exception as exc:
        log.debug("Cannot read RAW size for %s: %s", path, exc)
        return None

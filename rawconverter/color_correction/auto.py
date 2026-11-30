"""Automatic correction estimators. Each reads an image and returns adjustments."""
from __future__ import annotations

import numpy as np

from .adjustments import Adjustments
from .pipeline import luminance


def _rgb(image: np.ndarray) -> np.ndarray:
    arr = np.asarray(image, dtype=np.float32)
    if arr.ndim == 3 and arr.shape[2] == 4:
        arr = arr[:, :, :3]
    return arr


def _sample(image: np.ndarray, maximum: int = 512) -> np.ndarray:
    arr = _rgb(image)
    step = max(1, int(max(arr.shape[0], arr.shape[1]) // maximum))
    return arr[::step, ::step]


def auto_white_balance(image: np.ndarray, base: Adjustments | None = None) -> Adjustments:
    """Grey-world estimate mapped onto temperature and tint."""
    out = (base or Adjustments()).copy()
    arr = _sample(image)
    means = arr.reshape(-1, 3).mean(axis=0)
    if float(means.min()) <= 1e-5:
        return out
    grey = float(means.mean())
    gains = grey / means
    # temperature moves red up / blue down, tint moves green
    temperature = float(np.clip((gains[0] - gains[2]) / 0.7 * 100.0, -100.0, 100.0))
    tint = float(np.clip((1.0 - gains[1]) / 0.5 * 100.0, -100.0, 100.0))
    out.temperature = round(temperature, 1)
    out.tint = round(tint, 1)
    return out


def auto_exposure(image: np.ndarray, base: Adjustments | None = None,
                  target: float = 0.45) -> Adjustments:
    """Pick an exposure that brings the median luminance to ``target``.

    ``image`` should already carry the other adjustments, so the correction is
    added on top of the exposure already in ``base``.
    """
    out = (base or Adjustments()).copy()
    lum = luminance(_sample(image))
    median = float(np.median(lum))
    if median <= 1e-4:
        return out
    ev = float(out.exposure) + float(np.log2(target / median))
    out.exposure = round(float(np.clip(ev, -4.0, 4.0)), 2)
    return out


def auto_contrast(image: np.ndarray, base: Adjustments | None = None) -> Adjustments:
    """Stretch the tonal range using robust percentiles."""
    out = (base or Adjustments()).copy()
    lum = luminance(_sample(image))
    low = float(np.percentile(lum, 0.5))
    high = float(np.percentile(lum, 99.5))
    if high - low < 1e-3:
        return out
    # blacks slider is negative-to-darken; 0.15 of range per 100 units
    out.blacks = round(float(np.clip(-low / 0.15 * 100.0, -100.0, 100.0)), 1)
    out.whites = round(float(np.clip((1.0 - high) / 0.25 * 100.0, -100.0, 100.0)), 1)
    spread = high - low
    if spread < 0.55:
        out.contrast = round(float(np.clip((0.55 - spread) * 160.0, 0.0, 60.0)), 1)
    return out


def auto_color(image: np.ndarray, base: Adjustments | None = None) -> Adjustments:
    """White balance, exposure and contrast together, with a light saturation lift.

    Each stage measures the image as corrected by the stages before it, so the
    estimates do not fight each other.
    """
    from .pipeline import apply_adjustments

    sample = _sample(image)
    out = auto_white_balance(sample, (base or Adjustments()).copy())
    out = auto_exposure(apply_adjustments(sample, out), out)
    out = auto_contrast(apply_adjustments(sample, out), out)
    out = auto_exposure(apply_adjustments(sample, out), out)
    arr = apply_adjustments(sample, out)
    lum = luminance(arr)[..., None]
    chroma = float(np.abs(arr - lum).mean())
    if chroma < 0.06:
        out.saturation = round(float(np.clip((0.06 - chroma) * 400.0, 0.0, 25.0)), 1)
    return out

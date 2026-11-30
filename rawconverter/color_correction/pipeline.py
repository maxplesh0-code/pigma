"""Colour correction maths. Operates on float32 RGB arrays in 0..1.

Written to keep memory down on large RAW files: the working array is modified
in place wherever possible and the expensive blurs run at reduced resolution.
"""
from __future__ import annotations

import numpy as np

from .adjustments import Adjustments

_LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

#: Local contrast is a low frequency effect, so its blur is computed on a
#: downscaled copy. 900 pixels on the long edge is plenty and keeps it fast.
CLARITY_WORK_EDGE = 900


def _split_alpha(image: np.ndarray):
    if image.ndim == 3 and image.shape[2] == 4:
        return image[:, :, :3], image[:, :, 3:4]
    return image, None


def _box_blur(channel: np.ndarray, radius: int) -> np.ndarray:
    """Separable box blur via summed-area tables (float32, edge padded)."""
    if radius < 1:
        return channel
    out = channel
    for axis in (0, 1):
        length = out.shape[axis]
        r = min(radius, max(1, length // 2))
        pad = [(0, 0)] * out.ndim
        pad[axis] = (r, r)
        padded = np.pad(out, pad, mode="edge")
        cumulative = np.cumsum(padded, axis=axis, dtype=np.float32)
        zero_shape = list(cumulative.shape)
        zero_shape[axis] = 1
        cumulative = np.concatenate(
            [np.zeros(zero_shape, dtype=np.float32), cumulative], axis=axis
        )
        upper = np.take(cumulative, np.arange(2 * r + 1, 2 * r + 1 + length), axis=axis)
        lower = np.take(cumulative, np.arange(0, length), axis=axis)
        out = (upper - lower) / float(2 * r + 1)
    return out.astype(np.float32)


def gaussian_blur(image: np.ndarray, radius: float) -> np.ndarray:
    """Three box passes approximate a gaussian closely enough for local contrast."""
    r = max(1, int(round(radius / 2.0)))
    out = image.astype(np.float32, copy=True)
    for _ in range(3):
        out = _box_blur(out, r)
    return out


def _small_blur(image: np.ndarray) -> np.ndarray:
    """A 1-2-1 separable blur, applied twice. Cheap and allocation light."""
    out = image
    for _ in range(2):
        padded = np.pad(out, ((1, 1), (1, 1), (0, 0)), mode="edge")
        blurred = padded[:-2, 1:-1] + 2.0 * padded[1:-1, 1:-1] + padded[2:, 1:-1]
        blurred *= 0.25
        padded = np.pad(blurred, ((0, 0), (1, 1), (0, 0)), mode="edge")
        out = padded[:, :-2] + 2.0 * padded[:, 1:-1] + padded[:, 2:]
        out *= 0.25
    return out.astype(np.float32)


def luminance(rgb: np.ndarray) -> np.ndarray:
    """Rec. 709 luminance as a 2D array. Written out for speed."""
    out = rgb[:, :, 0] * float(_LUMA[0])
    out += rgb[:, :, 1] * float(_LUMA[1])
    out += rgb[:, :, 2] * float(_LUMA[2])
    return out


def _resize(array: np.ndarray, width: int, height: int) -> np.ndarray:
    from PIL import Image

    channels = [
        np.asarray(
            Image.fromarray(array[:, :, c], mode="F").resize((width, height),
                                                             Image.BILINEAR),
            dtype=np.float32)
        for c in range(array.shape[2])
    ]
    return np.stack(channels, axis=2)


def _temperature_tint(rgb: np.ndarray, temperature: float, tint: float) -> np.ndarray:
    if abs(temperature) < 1e-6 and abs(tint) < 1e-6:
        return rgb
    t = float(temperature) / 100.0
    g = float(tint) / 100.0
    gains = np.array([1.0 + 0.35 * t, 1.0 - 0.25 * g, 1.0 - 0.35 * t],
                     dtype=np.float32)
    gains /= float(np.dot(gains, _LUMA))
    rgb *= gains
    return np.clip(rgb, 0.0, 8.0, out=rgb)


def _levels(rgb: np.ndarray, blacks: float, whites: float) -> np.ndarray:
    if abs(blacks) < 1e-6 and abs(whites) < 1e-6:
        return rgb
    black_point = -float(blacks) / 100.0 * 0.15
    white_point = 1.0 + float(whites) / 100.0 * 0.25
    span = max(1e-4, white_point - black_point)
    rgb -= black_point
    rgb /= span
    return np.clip(rgb, 0.0, 4.0, out=rgb)


def _tone_regions(rgb: np.ndarray, highlights: float, shadows: float) -> np.ndarray:
    if abs(highlights) < 1e-6 and abs(shadows) < 1e-6:
        return rgb
    np.clip(rgb, 0.0, 1.0, out=rgb)
    lum = luminance(rgb)[..., None]
    if abs(shadows) > 1e-6:
        amount = float(shadows) / 100.0
        mask = np.clip(1.0 - lum * 2.0, 0.0, 1.0)
        mask **= 1.4
        exponent = 1.0 / (1.0 + 0.9 * amount) if amount > 0 else 1.0 - 0.7 * amount
        target = np.power(rgb, exponent)
        target -= rgb
        target *= mask
        rgb += target
        del target, mask
    if abs(highlights) > 1e-6:
        amount = float(highlights) / 100.0
        mask = np.clip((lum - 0.5) * 2.0, 0.0, 1.0)
        mask **= 1.4
        exponent = 1.0 / (1.0 - 0.8 * amount) if amount < 0 else 1.0 + 0.9 * amount
        target = 1.0 - np.power(1.0 - np.clip(rgb, 0.0, 1.0), exponent)
        target -= rgb
        target *= mask
        rgb += target
        del target, mask
    return np.clip(rgb, 0.0, 4.0, out=rgb)


def _contrast(rgb: np.ndarray, contrast: float) -> np.ndarray:
    if abs(contrast) < 1e-6:
        return rgb
    amount = float(contrast) / 100.0
    pivot = 0.4
    if amount > 0:
        np.clip(rgb, 0.0, 1.0, out=rgb)
        factor = 1.0 + 3.0 * amount
    else:
        factor = 1.0 / (1.0 - 0.75 * amount)
    rgb -= pivot
    rgb *= factor
    rgb += pivot
    return np.clip(rgb, 0.0, 1.0, out=rgb)


def _saturation(rgb: np.ndarray, saturation: float, vibrance: float) -> np.ndarray:
    if abs(saturation) < 1e-6 and abs(vibrance) < 1e-6:
        return rgb
    if abs(saturation) > 1e-6:
        factor = 1.0 + float(saturation) / 100.0
        lum = luminance(rgb)[..., None]
        rgb -= lum
        rgb *= factor
        rgb += lum
        del lum
    if abs(vibrance) > 1e-6:
        lum = luminance(rgb)[..., None]
        chroma = np.abs(rgb - lum).max(axis=2, keepdims=True)
        weight = np.clip(1.0 - chroma * 2.0, 0.0, 1.0)
        weight *= float(vibrance) / 100.0
        weight += 1.0
        rgb -= lum
        rgb *= weight
        rgb += lum
        del lum, chroma, weight
    return np.clip(rgb, 0.0, 4.0, out=rgb)


def _hue_rotate(rgb: np.ndarray, degrees: float) -> np.ndarray:
    if abs(degrees) < 1e-6:
        return rgb
    angle = np.deg2rad(float(degrees))
    cos_a, sin_a = float(np.cos(angle)), float(np.sin(angle))
    one_third = 1.0 / 3.0
    sqrt_third = float(np.sqrt(one_third))
    a = cos_a + (1.0 - cos_a) * one_third
    b = one_third * (1.0 - cos_a) - sqrt_third * sin_a
    c = one_third * (1.0 - cos_a) + sqrt_third * sin_a
    matrix = np.array([[a, b, c], [c, a, b], [b, c, a]], dtype=np.float32)
    rotated = rgb.reshape(-1, 3) @ matrix.T
    out = rotated.reshape(rgb.shape).astype(np.float32)
    return np.clip(out, 0.0, 4.0, out=out)


def _clarity(rgb: np.ndarray, clarity: float) -> np.ndarray:
    if abs(clarity) < 1e-6:
        return rgb
    amount = float(clarity) / 100.0 * 1.2
    height, width = rgb.shape[0], rgb.shape[1]
    longest = max(height, width)
    if longest > CLARITY_WORK_EDGE:
        scale = CLARITY_WORK_EDGE / float(longest)
        small_width = max(8, int(width * scale))
        small_height = max(8, int(height * scale))
        small = _resize(rgb, small_width, small_height)
        blurred_small = gaussian_blur(small, max(4.0, CLARITY_WORK_EDGE / 60.0))
        del small
        blurred = _resize(blurred_small, width, height)
        del blurred_small
    else:
        blurred = gaussian_blur(rgb, max(4.0, longest / 60.0))
    blurred -= rgb
    blurred *= -amount
    rgb += blurred
    del blurred
    return np.clip(rgb, 0.0, 4.0, out=rgb)


def _sharpen(rgb: np.ndarray, sharpness: float) -> np.ndarray:
    if sharpness <= 1e-6:
        return rgb
    amount = float(sharpness) / 100.0 * 1.8
    blurred = _small_blur(rgb)
    blurred -= rgb
    blurred *= -amount
    rgb += blurred
    del blurred
    return np.clip(rgb, 0.0, 4.0, out=rgb)


#: Point operations run on row blocks of about this many bytes, which keeps
#: the working set inside the CPU cache and avoids full size temporaries.
CHUNK_BYTES = 1 << 20


def _chunk_rows(width: int) -> int:
    per_row = max(1, width * 3 * 4)
    return max(16, min(2048, CHUNK_BYTES // per_row))


def _point_operations(block: np.ndarray, adj: Adjustments) -> np.ndarray:
    """Every adjustment whose result depends only on the pixel itself."""
    out = block
    if abs(adj.exposure) > 1e-6:
        out *= float(2.0 ** adj.exposure)
    out = _temperature_tint(out, adj.temperature, adj.tint)
    out = _levels(out, adj.blacks, adj.whites)
    out = _tone_regions(out, adj.highlights, adj.shadows)
    if abs(adj.brightness) > 1e-6:
        out += float(adj.brightness) / 100.0 * 0.25
    out = _contrast(out, adj.contrast)
    if abs(float(adj.gamma) - 1.0) > 1e-6:
        gamma = max(0.05, float(adj.gamma))
        np.clip(out, 0.0, 1.0, out=out)
        np.power(out, 1.0 / gamma, out=out)
    out = _hue_rotate(out, adj.hue)
    out = _saturation(out, adj.saturation, adj.vibrance)
    return out


def apply_adjustments(image: np.ndarray, adj: Adjustments | None) -> np.ndarray:
    """Apply every adjustment in a fixed, predictable order.

    The input array is never modified. Alpha, when present, is passed through.
    """
    if adj is None or adj.is_neutral():
        return image
    rgb, alpha = _split_alpha(np.asarray(image, dtype=np.float32))
    out = np.array(rgb, dtype=np.float32, copy=True)

    rows = _chunk_rows(out.shape[1])
    for start in range(0, out.shape[0], rows):
        stop = min(out.shape[0], start + rows)
        out[start:stop] = _point_operations(out[start:stop], adj)

    out = _clarity(out, adj.clarity)
    out = _sharpen_chunked(out, adj.sharpness, rows)

    np.clip(out, 0.0, 1.0, out=out)
    if alpha is not None:
        out = np.concatenate([out, np.clip(alpha, 0.0, 1.0)], axis=2)
    return out


def _sharpen_chunked(rgb: np.ndarray, sharpness: float, rows: int) -> np.ndarray:
    """Unsharp mask applied in row blocks with a halo so seams cannot appear."""
    if sharpness <= 1e-6:
        return rgb
    halo = 3
    height = rgb.shape[0]
    if height <= rows:
        return _sharpen(rgb, sharpness)
    result = np.empty_like(rgb)
    for start in range(0, height, rows):
        stop = min(height, start + rows)
        top = max(0, start - halo)
        bottom = min(height, stop + halo)
        block = np.array(rgb[top:bottom], dtype=np.float32, copy=True)
        block = _sharpen(block, sharpness)
        result[start:stop] = block[start - top:stop - top]
    return result

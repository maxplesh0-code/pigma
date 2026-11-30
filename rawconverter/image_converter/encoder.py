"""Encoding float arrays into the supported output formats."""
from __future__ import annotations

import logging
import os
import struct
import zlib

import numpy as np

from ..formats import ALPHA_FORMATS, JPEG_SUBSAMPLING
from .output_settings import OutputSettings

log = logging.getLogger(__name__)

_TIFF_COMPRESSION = {
    "none": None,
    "lzw": "tiff_lzw",
    "deflate": "tiff_deflate",
    "packbits": "packbits",
    "jpeg": "jpeg",
}


class EncodeError(RuntimeError):
    """Raised when an image cannot be written."""


def _flatten_alpha(array: np.ndarray) -> np.ndarray:
    """Composite RGBA onto white for formats without transparency."""
    if array.ndim != 3 or array.shape[2] != 4:
        return array
    alpha = array[:, :, 3:4]
    return np.clip(array[:, :, :3] * alpha + (1.0 - alpha), 0.0, 1.0)


def to_integer(array: np.ndarray, bit_depth: int) -> np.ndarray:
    maximum = (1 << bit_depth) - 1
    scaled = np.clip(array, 0.0, 1.0) * maximum + 0.5
    dtype = np.uint16 if bit_depth > 8 else np.uint8
    return scaled.astype(dtype)


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    return (struct.pack(">I", len(payload)) + tag + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))


def write_png16(path: str, array: np.ndarray, compression: int = 6,
                exif_bytes: bytes | None = None,
                icc_profile: bytes | None = None) -> None:
    """16-bit PNG writer. Pillow cannot save 16-bit colour PNGs."""
    data = to_integer(array, 16)
    if data.ndim != 3 or data.shape[2] not in (3, 4):
        raise EncodeError("16-bit PNG needs an RGB or RGBA image")
    height, width, channels = data.shape
    colour_type = 2 if channels == 3 else 6
    # Build the filtered scan lines in one go: a leading zero byte per row
    # (filter type "none") followed by the big endian samples.
    stride = width * channels * 2
    scanlines = np.empty((height, stride + 1), dtype=np.uint8)
    scanlines[:, 0] = 0
    scanlines[:, 1:] = data.astype(">u2").view(np.uint8).reshape(height, stride)
    raw = scanlines.tobytes()

    chunk = _png_chunk
    header = struct.pack(">IIBBBBB", width, height, 16, colour_type, 0, 0, 0)
    # Deflate dominates the cost on large 16-bit images, so the level is
    # capped: higher levels cost seconds and save very little on photographs.
    level = max(0, min(6, int(compression)))
    body = zlib.compress(raw, level)
    with open(path, "wb") as handle:
        handle.write(b"\x89PNG\r\n\x1a\n")
        handle.write(chunk(b"IHDR", header))
        if icc_profile:
            payload = b"ICC profile\x00\x00" + zlib.compress(icc_profile, 9)
            handle.write(chunk(b"iCCP", payload))
        if exif_bytes:
            payload = exif_bytes
            if payload.startswith(b"Exif\x00\x00"):
                payload = payload[6:]
            if payload[:2] in (b"II", b"MM"):
                handle.write(chunk(b"eXIf", payload))
        handle.write(chunk(b"IDAT", body))
        handle.write(chunk(b"IEND", b""))


def write_tiff16(path: str, array: np.ndarray, settings: OutputSettings,
                 icc_profile: bytes | None = None,
                 tiff_tags: dict | None = None) -> None:
    """16-bit TIFF writer. Pillow cannot save 16-bit colour TIFFs.

    LZW, PackBits and JPEG apply to 8-bit output only; 16-bit uses Deflate,
    which is lossless and widely supported.
    """
    import tifffile

    data = to_integer(array, 16)
    compression = None if settings.tiff_compression == "none" else "deflate"
    kwargs = dict(photometric="rgb", compression=compression)
    if data.shape[2] == 4:
        kwargs["extrasamples"] = "unassalpha"
    if icc_profile:
        kwargs["iccprofile"] = icc_profile
    extratags = []
    for code, value in sorted((tiff_tags or {}).items()):
        if int(code) == 305:
            continue  # tifffile writes its own Software tag
        if isinstance(value, str) and value:
            extratags.append((int(code), 2, len(value) + 1, value, True))
    if extratags:
        kwargs["extratags"] = extratags
    try:
        tifffile.imwrite(path, data, **kwargs)
    except Exception as exc:
        raise EncodeError(f"Cannot write 16-bit TIFF: {exc}") from exc


def save_array(array: np.ndarray, path: str, settings: OutputSettings,
               exif_bytes: bytes | None = None,
               icc_profile: bytes | None = None,
               tiff_tags: dict | None = None) -> None:
    """Write ``array`` (float32 0..1) to ``path`` using ``settings``."""
    from PIL import Image

    fmt = settings.format.upper()
    data = np.asarray(array, dtype=np.float32)
    if data.ndim == 2:
        data = np.repeat(data[:, :, None], 3, axis=2)
    if fmt not in ALPHA_FORMATS or (fmt == "PNG" and not settings.png_preserve_alpha):
        data = _flatten_alpha(data)

    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)

    bit_depth = settings.bit_depth_for_format()

    if fmt == "PNG" and bit_depth == 16:
        write_png16(path, data, settings.png_compression, exif_bytes, icc_profile)
        return

    if fmt == "TIFF" and bit_depth == 16:
        write_tiff16(path, data, settings, icc_profile, tiff_tags)
        return

    integers = to_integer(data, 8)
    image = Image.fromarray(integers, "RGBA" if integers.shape[2] == 4 else "RGB")

    options: dict = {}
    if exif_bytes and fmt in ("JPEG", "WEBP", "AVIF", "PNG"):
        options["exif"] = exif_bytes
    if icc_profile and fmt in ("JPEG", "WEBP", "TIFF", "AVIF", "PNG"):
        options["icc_profile"] = icc_profile

    if fmt == "JPEG":
        options.update(
            quality=int(max(1, min(100, settings.jpeg_quality))),
            subsampling=JPEG_SUBSAMPLING.get(settings.jpeg_subsampling, 2),
            progressive=bool(settings.jpeg_progressive),
            optimize=True,
        )
    elif fmt == "PNG":
        options.update(compress_level=int(max(0, min(9, settings.png_compression))))
    elif fmt == "WEBP":
        options.update(quality=int(max(1, min(100, settings.webp_quality))),
                       lossless=bool(settings.webp_lossless), method=4)
    elif fmt == "AVIF":
        options.update(quality=int(max(1, min(100, settings.avif_quality))))
        if settings.avif_lossless:
            options["lossless"] = True
        if bit_depth > 8:
            options["bits"] = int(bit_depth)
    elif fmt == "TIFF":
        compression = _TIFF_COMPRESSION.get(settings.tiff_compression, "tiff_lzw")
        if compression:
            options["compression"] = compression
        # libtiff rejects a packed EXIF block, so write real TIFF tags instead.
        if tiff_tags:
            from PIL.TiffImagePlugin import ImageFileDirectory_v2
            directory = ImageFileDirectory_v2()
            for code, value in tiff_tags.items():
                try:
                    directory[int(code)] = str(value)
                except Exception:
                    continue
            options["tiffinfo"] = directory
    elif fmt == "BMP":
        options = {}

    try:
        image.save(path, format=fmt, **options)
    except Exception as exc:
        # Retry without metadata: some encoders reject odd EXIF blocks.
        stripped = {k: v for k, v in options.items() if k not in ("exif", "icc_profile")}
        if stripped != options:
            log.warning("Saving %s with metadata failed (%s), retrying without", path, exc)
            try:
                image.save(path, format=fmt, **stripped)
                return
            except Exception as exc2:
                raise EncodeError(f"Cannot write {fmt}: {exc2}") from exc2
        raise EncodeError(f"Cannot write {fmt}: {exc}") from exc

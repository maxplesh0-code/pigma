"""Metadata extraction. Only reports values that are actually present."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from fractions import Fraction

from ..formats import is_raw

log = logging.getLogger(__name__)


@dataclass
class ImageInfo:
    """Facts about a source image. ``None`` means the file does not say."""

    path: str
    filename: str = ""
    extension: str = ""
    file_size: int = 0
    width: int | None = None
    height: int | None = None
    is_raw: bool = False
    camera_make: str | None = None
    camera_model: str | None = None
    lens: str | None = None
    iso: int | None = None
    shutter_speed: str | None = None
    aperture: str | None = None
    focal_length: str | None = None
    date_taken: str | None = None
    color_space: str | None = None
    orientation: int | None = None
    gps: str | None = None
    bit_depth: int | None = None
    exif: dict = field(default_factory=dict)

    @property
    def resolution(self) -> str:
        if self.width and self.height:
            return f"{self.width} x {self.height}"
        return ""

    @property
    def megapixels(self) -> float | None:
        if self.width and self.height:
            return round(self.width * self.height / 1_000_000.0, 1)
        return None


def _format_shutter(value) -> str | None:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    if seconds >= 1:
        return f"{seconds:g} s"
    return f"1/{int(round(1.0 / seconds))} s"


def _ratio(value) -> float | None:
    try:
        if hasattr(value, "num") and hasattr(value, "den"):
            return float(value.num) / float(value.den or 1)
        if isinstance(value, (tuple, list)) and len(value) == 2:
            return float(value[0]) / float(value[1] or 1)
        return float(Fraction(str(value)))
    except Exception:
        return None


def _clean(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip().strip("\x00")
    return text or None


def _read_with_exifread(path: str) -> dict:
    try:
        import exifread
    except Exception:  # pragma: no cover
        return {}
    try:
        with open(path, "rb") as handle:
            tags = exifread.process_file(handle, details=False)
    except Exception as exc:
        log.debug("exifread failed on %s: %s", path, exc)
        return {}
    return {str(k): v for k, v in tags.items()}


def _png_bit_depth(path: str) -> int | None:
    """Read the real bit depth out of a PNG header (Pillow reports 8 for 16-bit RGB)."""
    try:
        with open(path, "rb") as handle:
            header = handle.read(26)
        if header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR":
            return int(header[24])
    except OSError:
        pass
    return None


def _pillow_info(path: str, info: ImageInfo) -> None:
    try:
        from PIL import Image, ExifTags
    except Exception:  # pragma: no cover
        return
    try:
        with Image.open(path) as image:
            info.width, info.height = image.size
            mode_depth = {"1": 1, "L": 8, "P": 8, "RGB": 8, "RGBA": 8,
                          "I;16": 16, "I": 32, "F": 32}
            info.bit_depth = mode_depth.get(image.mode)
            try:
                bits = image.tag_v2.get(258) if hasattr(image, "tag_v2") else None
                if bits:
                    info.bit_depth = int(max(bits) if isinstance(bits, (tuple, list)) else bits)
                elif getattr(image, "bits", None):
                    info.bit_depth = int(image.bits)
            except Exception:
                pass
            if image.info.get("icc_profile"):
                info.color_space = info.color_space or "Embedded ICC profile"
            try:
                exif = image.getexif()
            except Exception:
                exif = None
            if exif:
                for tag_id, value in exif.items():
                    name = ExifTags.TAGS.get(tag_id, str(tag_id))
                    info.exif.setdefault(name, _clean(value))
                try:
                    ifd = exif.get_ifd(0x8769)
                except Exception:
                    ifd = {}
                for tag_id, value in (ifd or {}).items():
                    name = ExifTags.TAGS.get(tag_id, str(tag_id))
                    info.exif.setdefault(name, _clean(value))
    except Exception as exc:
        log.debug("Pillow could not inspect %s: %s", path, exc)


def read_info(path: str, fast: bool = False) -> ImageInfo:
    """Collect everything known about ``path`` without developing the image."""
    info = ImageInfo(path=path)
    info.filename = os.path.basename(path)
    info.extension = os.path.splitext(path)[1].lower().lstrip(".")
    try:
        info.file_size = os.path.getsize(path)
    except OSError:
        info.file_size = 0
    info.is_raw = is_raw(path)

    if not info.is_raw:
        _pillow_info(path, info)
        if info.extension == "png":
            info.bit_depth = _png_bit_depth(path) or info.bit_depth

    tags = _read_with_exifread(path)
    for key, value in tags.items():
        if key.startswith(("JPEGThumbnail", "TIFFThumbnail", "Thumbnail")):
            continue
        short = key.split(" ", 1)[-1]
        info.exif.setdefault(short, _clean(value))

    def tag(*names):
        for name in names:
            for key in (name, f"Image {name}", f"EXIF {name}"):
                if key in tags:
                    return tags[key]
            if name in info.exif:
                return info.exif[name]
        return None

    info.camera_make = _clean(tag("Make"))
    info.camera_model = _clean(tag("Model"))
    info.lens = _clean(tag("LensModel", "LensType", "Lens", "LensSpecification",
                           "LensInfo", "LensID"))
    iso = tag("ISOSpeedRatings", "PhotographicSensitivity", "ISO")
    try:
        if iso is not None:
            values = getattr(iso, "values", None)
            info.iso = int(values[0] if isinstance(values, list) and values else str(iso).split(",")[0].strip("[] "))
    except Exception:
        info.iso = None
    exposure = tag("ExposureTime")
    if exposure is not None:
        values = getattr(exposure, "values", None)
        info.shutter_speed = _format_shutter(_ratio(values[0] if isinstance(values, list) and values else exposure))
        if info.shutter_speed is None:
            info.shutter_speed = _clean(exposure)
    fnumber = tag("FNumber", "ApertureValue")
    if fnumber is not None:
        values = getattr(fnumber, "values", None)
        number = _ratio(values[0] if isinstance(values, list) and values else fnumber)
        info.aperture = f"f/{number:g}" if number else _clean(fnumber)
    focal = tag("FocalLength")
    if focal is not None:
        values = getattr(focal, "values", None)
        number = _ratio(values[0] if isinstance(values, list) and values else focal)
        info.focal_length = f"{number:g} mm" if number else _clean(focal)
    info.date_taken = _clean(tag("DateTimeOriginal", "DateTimeDigitized", "DateTime"))
    info.color_space = _clean(tag("ColorSpace")) or info.color_space
    orientation = tag("Orientation")
    if orientation is not None:
        values = getattr(orientation, "values", None)
        try:
            info.orientation = int(values[0]) if isinstance(values, list) and values else int(str(orientation))
        except Exception:
            info.orientation = None
    lat = tag("GPSLatitude")
    lon = tag("GPSLongitude")
    if lat is not None and lon is not None:
        info.gps = f"{_clean(lat)} {_clean(tag('GPSLatitudeRef') or '')}, " \
                   f"{_clean(lon)} {_clean(tag('GPSLongitudeRef') or '')}".strip()

    if info.is_raw and not fast:
        from ..raw_processor.decoder import raw_dimensions
        size = raw_dimensions(path)
        if size:
            info.width, info.height = size
        info.bit_depth = info.bit_depth or 16

    if info.width is None or info.height is None:
        for wkey, hkey in (("ExifImageWidth", "ExifImageLength"),
                           ("PixelXDimension", "PixelYDimension"),
                           ("ImageWidth", "ImageLength")):
            try:
                width = int(str(info.exif.get(wkey)))
                height = int(str(info.exif.get(hkey)))
            except (TypeError, ValueError):
                continue
            info.width, info.height = width, height
            break

    info.exif = {k: v for k, v in info.exif.items() if v}
    return info


def human_size(number: int) -> str:
    size = float(number)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} GB"

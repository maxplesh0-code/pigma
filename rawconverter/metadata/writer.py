"""Metadata transfer into converted files."""
from __future__ import annotations

import logging

from .reader import ImageInfo

log = logging.getLogger(__name__)

_GPS_IFD = "GPS"


def _piexif():
    try:
        import piexif
    except Exception as exc:  # pragma: no cover
        log.debug("piexif unavailable: %s", exc)
        return None
    return piexif


def source_exif_bytes(path: str) -> bytes | None:
    """EXIF block of a standard image file, if it has one."""
    piexif = _piexif()
    if piexif is None:
        return None
    try:
        data = piexif.load(path)
        data.pop("thumbnail", None)
        data["1st"] = {}
        return piexif.dump(data)
    except Exception as exc:
        log.debug("No readable EXIF in %s: %s", path, exc)
        return None


def _rational(value: float, denominator: int = 100):
    return (int(round(float(value) * denominator)), denominator)


def build_exif_bytes(info: ImageInfo, width: int, height: int,
                     keep_gps: bool = False,
                     software: str | None = None) -> bytes | None:
    """Create a fresh EXIF block from values read off the source file.

    Nothing is invented: a field is written only when the source provided it.
    """
    piexif = _piexif()
    if piexif is None:
        return None
    zeroth: dict = {}
    exif: dict = {}
    gps: dict = {}

    if info.camera_make:
        zeroth[piexif.ImageIFD.Make] = info.camera_make.encode("utf-8", "replace")
    if info.camera_model:
        zeroth[piexif.ImageIFD.Model] = info.camera_model.encode("utf-8", "replace")
    if software:
        zeroth[piexif.ImageIFD.Software] = software.encode("utf-8", "replace")
    zeroth[piexif.ImageIFD.Orientation] = 1
    if info.date_taken:
        stamp = info.date_taken.encode("utf-8", "replace")
        zeroth[piexif.ImageIFD.DateTime] = stamp
        exif[piexif.ExifIFD.DateTimeOriginal] = stamp
        exif[piexif.ExifIFD.DateTimeDigitized] = stamp
    if info.lens:
        exif[piexif.ExifIFD.LensModel] = info.lens.encode("utf-8", "replace")
    if info.iso:
        exif[piexif.ExifIFD.ISOSpeedRatings] = int(info.iso)
    if info.shutter_speed:
        text = info.shutter_speed.replace(" s", "").strip()
        try:
            if text.startswith("1/"):
                exif[piexif.ExifIFD.ExposureTime] = (1, int(float(text[2:])))
            else:
                exif[piexif.ExifIFD.ExposureTime] = _rational(float(text), 1000)
        except ValueError:
            pass
    if info.aperture:
        try:
            exif[piexif.ExifIFD.FNumber] = _rational(float(info.aperture.lstrip("f/")), 10)
        except ValueError:
            pass
    if info.focal_length:
        try:
            exif[piexif.ExifIFD.FocalLength] = _rational(
                float(info.focal_length.replace("mm", "").strip()), 10)
        except ValueError:
            pass
    exif[piexif.ExifIFD.PixelXDimension] = int(width)
    exif[piexif.ExifIFD.PixelYDimension] = int(height)

    if keep_gps and info.exif:
        for key, tag in (("GPSLatitudeRef", piexif.GPSIFD.GPSLatitudeRef),
                         ("GPSLongitudeRef", piexif.GPSIFD.GPSLongitudeRef)):
            value = info.exif.get(key)
            if value:
                gps[tag] = str(value)[:1].encode("ascii", "replace")

    try:
        return piexif.dump({"0th": zeroth, "Exif": exif, _GPS_IFD: gps,
                            "1st": {}, "thumbnail": None})
    except Exception as exc:
        log.debug("Could not build EXIF: %s", exc)
        return None


def adapt_exif_bytes(exif_bytes: bytes | None, width: int, height: int,
                     keep_gps: bool = True) -> bytes | None:
    """Fix size and orientation in an existing EXIF block, optionally dropping GPS."""
    piexif = _piexif()
    if piexif is None or not exif_bytes:
        return exif_bytes
    try:
        data = piexif.load(exif_bytes)
        data.setdefault("0th", {})[piexif.ImageIFD.Orientation] = 1
        data.setdefault("Exif", {})[piexif.ExifIFD.PixelXDimension] = int(width)
        data["Exif"][piexif.ExifIFD.PixelYDimension] = int(height)
        if not keep_gps:
            data[_GPS_IFD] = {}
        data["thumbnail"] = None
        data["1st"] = {}
        return piexif.dump(data)
    except Exception as exc:
        log.debug("Could not adapt EXIF: %s", exc)
        return None


def srgb_profile_bytes() -> bytes | None:
    """An sRGB ICC profile, generated with littleCMS."""
    try:
        from PIL import ImageCms
        profile = ImageCms.createProfile("sRGB")
        return ImageCms.ImageCmsProfile(profile).tobytes()
    except Exception as exc:
        log.debug("Cannot build sRGB profile: %s", exc)
        return None

"""End to end conversion of a single file. UI free, safe to call off the main thread."""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field

from .. import APP_NAME, APP_VERSION
from ..color_correction.adjustments import Adjustments
from ..color_correction.pipeline import apply_adjustments
from ..metadata.reader import ImageInfo, read_info
from ..metadata.writer import (
    adapt_exif_bytes,
    build_exif_bytes,
    srgb_profile_bytes,
)
from ..raw_processor.raw_params import RawSettings
from .encoder import EncodeError, save_array
from .loader import ImageLoadError, load_image
from .naming import resolve_output_path
from .output_settings import OutputSettings
from .resize import resize_for_output

log = logging.getLogger(__name__)

SOFTWARE_TAG = f"{APP_NAME} {APP_VERSION}"


@dataclass
class ConversionRequest:
    source: str
    output: OutputSettings
    raw: RawSettings = field(default_factory=RawSettings)
    adjustments: Adjustments | None = None
    apply_color_correction: bool = False
    common_root: str | None = None
    reserved_paths: set | None = None
    destination: str | None = None   # pre-resolved path, used by batch runs


@dataclass
class ConversionResult:
    source: str
    success: bool
    output_path: str | None = None
    error: str | None = None
    seconds: float = 0.0
    width: int | None = None
    height: int | None = None
    output_size: int | None = None


def _tiff_tags(info: ImageInfo) -> dict:
    tags = {305: SOFTWARE_TAG}
    if info.camera_make:
        tags[271] = info.camera_make
    if info.camera_model:
        tags[272] = info.camera_model
    if info.date_taken:
        tags[306] = info.date_taken
    return tags


def _metadata_for_output(info: ImageInfo, loaded, settings: OutputSettings,
                         width: int, height: int):
    exif_bytes = None
    if settings.preserve_exif:
        if loaded.exif_bytes:
            exif_bytes = adapt_exif_bytes(loaded.exif_bytes, width, height,
                                          keep_gps=settings.preserve_gps)
        if not exif_bytes:
            exif_bytes = build_exif_bytes(info, width, height,
                                          keep_gps=settings.preserve_gps,
                                          software=SOFTWARE_TAG)
    icc = None
    if settings.preserve_icc:
        icc = loaded.icc_profile
        if not icc and loaded.from_raw:
            icc = srgb_profile_bytes()
    return exif_bytes, icc


def convert(request: ConversionRequest,
            should_cancel=None,
            progress=None) -> ConversionResult:
    """Convert one file. Originals are opened read only and never written to."""
    started = time.perf_counter()
    source = request.source

    def cancelled() -> bool:
        return bool(should_cancel and should_cancel())

    def report(fraction: float) -> None:
        if progress:
            progress(max(0.0, min(1.0, fraction)))

    if not os.path.isfile(source):
        return ConversionResult(source, False, error="File no longer exists")

    try:
        report(0.05)
        info = read_info(source, fast=True)
        if cancelled():
            return ConversionResult(source, False, error="Cancelled")

        report(0.1)
        loaded = load_image(source, request.raw,
                            preserve_orientation=request.output.preserve_orientation)
        if cancelled():
            return ConversionResult(source, False, error="Cancelled")

        report(0.55)
        image = loaded.image
        if request.apply_color_correction and request.adjustments is not None:
            image = apply_adjustments(image, request.adjustments)
        if cancelled():
            return ConversionResult(source, False, error="Cancelled")

        report(0.7)
        image = resize_for_output(image, request.output)
        height, width = image.shape[0], image.shape[1]
        info.width = info.width or width
        info.height = info.height or height

        exif_bytes, icc = _metadata_for_output(info, loaded, request.output,
                                               width, height)
        if cancelled():
            return ConversionResult(source, False, error="Cancelled")

        report(0.8)
        destination = request.destination
        if not destination:
            destination = resolve_output_path(source, request.output,
                                              request.common_root,
                                              request.reserved_paths)
            if request.reserved_paths is not None:
                request.reserved_paths.add(destination)

        save_array(image, destination, request.output, exif_bytes, icc,
                   tiff_tags=_tiff_tags(info))
        report(1.0)

        size = os.path.getsize(destination) if os.path.exists(destination) else None
        return ConversionResult(source, True, output_path=destination,
                                seconds=time.perf_counter() - started,
                                width=width, height=height, output_size=size)
    except (ImageLoadError, EncodeError) as exc:
        log.warning("Conversion failed for %s: %s", source, exc)
        return ConversionResult(source, False, error=str(exc),
                                seconds=time.perf_counter() - started)
    except MemoryError:
        log.exception("Out of memory converting %s", source)
        return ConversionResult(source, False,
                                error="Not enough memory for this image",
                                seconds=time.perf_counter() - started)
    except Exception as exc:  # keep the batch alive whatever happens
        log.exception("Unexpected failure converting %s", source)
        return ConversionResult(source, False, error=f"{type(exc).__name__}: {exc}",
                                seconds=time.perf_counter() - started)

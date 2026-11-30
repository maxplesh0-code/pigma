"""Self test: build a valid DNG, develop it and convert it to every format.

The DNG is generated rather than shipped, and LibRaw reads it through the same
code path it uses for Sony ARW and every other RAW format. The packaged
application runs this with ``RAWImageConverter.exe --selftest``, which is how
the installer build verifies that RAW decoding and every encoder work inside
the frozen executable.
"""
from __future__ import annotations

import os
import struct

import numpy as np

BYTE, ASCII, SHORT, LONG, RATIONAL, SRATIONAL = 1, 2, 3, 4, 5, 10
_SIZES = {BYTE: 1, ASCII: 1, SHORT: 2, LONG: 4, RATIONAL: 8, SRATIONAL: 8}


def _pack(kind: int, values) -> bytes:
    if kind == ASCII:
        return values.encode("ascii") + b"\x00"
    if kind == BYTE:
        return bytes(values)
    if kind == SHORT:
        return struct.pack("<" + "H" * len(values), *values)
    if kind == LONG:
        return struct.pack("<" + "I" * len(values), *values)
    if kind == RATIONAL:
        return b"".join(struct.pack("<II", n, d) for n, d in values)
    if kind == SRATIONAL:
        return b"".join(struct.pack("<ii", n, d) for n, d in values)
    raise ValueError(kind)


def _count(kind: int, values) -> int:
    return len(values) + 1 if kind == ASCII else len(values)


def _build_ifd(entries, extra_base: int, next_ifd: int = 0):
    """Return (ifd_bytes, extra_bytes). ``extra_base`` is where extras will live."""
    entries = sorted(entries, key=lambda e: e[0])
    ifd = struct.pack("<H", len(entries))
    extra = bytearray()
    extra_offset = extra_base
    for tag, kind, values in entries:
        payload = _pack(kind, values)
        count = _count(kind, values)
        if len(payload) <= 4:
            field = payload + b"\x00" * (4 - len(payload))
        else:
            field = struct.pack("<I", extra_offset)
            if len(payload) % 2:
                payload += b"\x00"
            extra += payload
            extra_offset += len(payload)
        ifd += struct.pack("<HHI", tag, kind, count) + field
    ifd += struct.pack("<I", next_ifd)
    return ifd, bytes(extra)


def _bayer(width: int, height: int, seed: int = 7) -> np.ndarray:
    """RGGB mosaic of a simple colour ramp plus mild noise."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    red = 0.25 + 0.55 * (xx / max(1, width - 1))
    green = 0.30 + 0.45 * (yy / max(1, height - 1))
    blue = 0.65 - 0.40 * (xx / max(1, width - 1))
    mosaic = np.zeros((height, width), dtype=np.float32)
    mosaic[0::2, 0::2] = red[0::2, 0::2]
    mosaic[0::2, 1::2] = green[0::2, 1::2]
    mosaic[1::2, 0::2] = green[1::2, 0::2]
    mosaic[1::2, 1::2] = blue[1::2, 1::2]
    mosaic += rng.normal(0.0, 0.004, mosaic.shape).astype(np.float32)
    return np.clip(mosaic, 0.0, 1.0)


def write_dng(path: str, width: int = 160, height: int = 120,
              make: str = "Sony", model: str = "ILCE-7M3",
              lens: str = "FE 85mm F1.8", iso: int = 800,
              date: str = "2024:05:17 14:32:10") -> str:
    """Write a single-IFD uncompressed 16-bit CFA DNG and return ``path``."""
    width += width % 2
    height += height % 2
    pixels = (_bayer(width, height) * 65535.0).astype("<u2")
    image_bytes = pixels.tobytes()

    exif_entries = [
        (0x829A, RATIONAL, [(1, 250)]),            # ExposureTime
        (0x829D, RATIONAL, [(18, 10)]),            # FNumber
        (0x8827, SHORT, [iso]),                    # ISOSpeedRatings
        (0x9003, ASCII, date),                     # DateTimeOriginal
        (0x9004, ASCII, date),                     # DateTimeDigitized
        (0x920A, RATIONAL, [(85, 1)]),             # FocalLength
        (0xA434, ASCII, lens),                     # LensModel
        (0xA402, SHORT, [0]),                      # ExposureMode
    ]
    colour_matrix = [(6722, 10000), (-635, 10000), (-963, 10000),
                     (-4287, 10000), (12460, 10000), (2028, 10000),
                     (-908, 10000), (2162, 10000), (5668, 10000)]

    # Layout: header | IFD0 | extras0 | EXIF IFD | extrasE | image data.
    # Build twice: the first pass measures, the second writes real offsets.
    def assemble(image_offset: int, exif_offset: int):
        main_entries = [
            (0x00FE, LONG, [0]),                        # NewSubfileType
            (0x0100, LONG, [width]),                    # ImageWidth
            (0x0101, LONG, [height]),                   # ImageLength
            (0x0102, SHORT, [16]),                      # BitsPerSample
            (0x0103, SHORT, [1]),                       # Compression: none
            (0x0106, SHORT, [32803]),                   # PhotometricInterpretation: CFA
            (0x010F, ASCII, make),                      # Make
            (0x0110, ASCII, model),                     # Model
            (0x0111, LONG, [image_offset]),             # StripOffsets
            (0x0112, SHORT, [1]),                       # Orientation
            (0x0115, SHORT, [1]),                       # SamplesPerPixel
            (0x0116, LONG, [height]),                   # RowsPerStrip
            (0x0117, LONG, [len(image_bytes)]),         # StripByteCounts
            (0x011C, SHORT, [1]),                       # PlanarConfiguration
            (0x0131, ASCII, "make_dng"),                # Software
            (0x0132, ASCII, date),                      # DateTime
            (0x8298, ASCII, "Test fixture"),            # Copyright
            (0x8769, LONG, [exif_offset]),              # ExifIFDPointer
            (0x828D, SHORT, [2, 2]),                    # CFARepeatPatternDim
            (0x828E, BYTE, [0, 1, 1, 2]),               # CFAPattern: RGGB
            (0xC612, BYTE, [1, 4, 0, 0]),               # DNGVersion
            (0xC613, BYTE, [1, 1, 0, 0]),               # DNGBackwardVersion
            (0xC614, ASCII, f"{make} {model}"),         # UniqueCameraModel
            (0xC61A, SHORT, [0]),                       # BlackLevel
            (0xC61D, LONG, [65535]),                    # WhiteLevel
            (0xC621, SRATIONAL, colour_matrix),         # ColorMatrix1
            (0xC65A, SHORT, [21]),                      # CalibrationIlluminant1: D65
            (0xC62A, SRATIONAL, [(0, 100)]),            # BaselineExposure
            (0xC628, RATIONAL, [(52, 100), (100, 100), (65, 100)]),  # AsShotNeutral
        ]
        ifd0_size = 2 + 12 * len(main_entries) + 4
        extras0_base = 8 + ifd0_size
        ifd0, extras0 = _build_ifd(main_entries, extras0_base)
        exif_size = 2 + 12 * len(exif_entries) + 4
        exif_base = extras0_base + len(extras0)
        exif_ifd, extras_e = _build_ifd(exif_entries, exif_base + exif_size)
        return ifd0, extras0, exif_ifd, extras_e, exif_base

    ifd0, extras0, exif_ifd, extras_e, exif_base = assemble(0, 0)
    image_offset = exif_base + len(exif_ifd) + len(extras_e)
    ifd0, extras0, exif_ifd, extras_e, exif_base = assemble(image_offset, exif_base)

    with open(path, "wb") as handle:
        handle.write(b"II" + struct.pack("<HI", 42, 8))
        handle.write(ifd0)
        handle.write(extras0)
        handle.write(exif_ifd)
        handle.write(extras_e)
        handle.write(image_bytes)
    return path


def run_selftest(verbose: bool = True) -> int:
    """Decode a generated RAW and write every output format. Returns an exit code."""
    import shutil
    import tempfile

    from .color_correction.adjustments import Adjustments
    from .formats import OUTPUT_FORMATS
    from .image_converter.converter import ConversionRequest, convert
    from .image_converter.output_settings import OutputSettings
    from .metadata.reader import read_info
    from .raw_processor.raw_params import RawSettings

    folder = tempfile.mkdtemp(prefix="ricselftest")
    failures = []
    try:
        source = write_dng(os.path.join(folder, "selftest.dng"), 320, 240)
        info = read_info(source)
        if info.camera_model != "ILCE-7M3" or info.iso != 800:
            failures.append("metadata was not read from the RAW file")
        if verbose:
            print(f"RAW metadata: {info.camera_make} {info.camera_model} "
                  f"ISO {info.iso} {info.resolution}")

        for fmt in OUTPUT_FORMATS:
            settings = OutputSettings(format=fmt, output_dir=os.path.join(folder, "out"),
                                      tiff_bit_depth=16, png_bit_depth=16,
                                      avif_bit_depth=10)
            result = convert(ConversionRequest(
                source, settings, RawSettings(bit_depth=16),
                Adjustments(exposure=0.25, contrast=15, saturation=10, sharpness=30),
                apply_color_correction=True))
            if not result.success:
                failures.append(f"{fmt}: {result.error}")
            elif verbose:
                print(f"{fmt:5s} ok  {result.width}x{result.height}  "
                      f"{(result.output_size or 0) / 1024:.0f} KB")
    except Exception as exc:  # pragma: no cover - reported, not raised
        failures.append(f"unexpected error: {exc}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    if failures:
        print("SELF TEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELF TEST PASSED")
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(run_selftest())

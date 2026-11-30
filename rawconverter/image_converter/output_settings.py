"""Output format and destination settings."""
from __future__ import annotations

from dataclasses import dataclass, asdict, fields

RESIZE_NONE = "none"
RESIZE_PERCENT = "percent"
RESIZE_DIMENSIONS = "dimensions"
RESIZE_LONG_EDGE = "long_edge"
RESIZE_MODES = [RESIZE_NONE, RESIZE_PERCENT, RESIZE_DIMENSIONS, RESIZE_LONG_EDGE]
RESIZE_LABELS = {
    RESIZE_NONE: "No resizing",
    RESIZE_PERCENT: "Percentage of original",
    RESIZE_DIMENSIONS: "Width and height",
    RESIZE_LONG_EDGE: "Longest edge",
}

STRUCTURE_SINGLE = "single"
STRUCTURE_MIRROR = "mirror"
STRUCTURE_BY_FORMAT = "by_format"
STRUCTURES = [STRUCTURE_SINGLE, STRUCTURE_MIRROR, STRUCTURE_BY_FORMAT]
STRUCTURE_LABELS = {
    STRUCTURE_SINGLE: "All files in one folder",
    STRUCTURE_MIRROR: "Preserve original folder structure",
    STRUCTURE_BY_FORMAT: "Create a subfolder per format",
}


@dataclass
class OutputSettings:
    """Everything about how and where a converted file is written."""

    format: str = "JPEG"

    jpeg_quality: int = 95
    jpeg_subsampling: str = "4:2:0"
    jpeg_progressive: bool = False

    png_compression: int = 6
    png_preserve_alpha: bool = True

    webp_quality: int = 90
    webp_lossless: bool = False

    avif_quality: int = 80
    avif_lossless: bool = False
    avif_bit_depth: int = 8

    tiff_compression: str = "lzw"
    tiff_bit_depth: int = 8

    png_bit_depth: int = 8

    preserve_exif: bool = True
    preserve_orientation: bool = True
    preserve_icc: bool = True
    preserve_gps: bool = False

    resize_mode: str = RESIZE_NONE
    resize_percent: float = 100.0
    resize_width: int = 1920
    resize_height: int = 1080
    resize_long_edge: int = 2048
    keep_aspect_ratio: bool = True
    allow_upscale: bool = False

    prefix: str = ""
    suffix: str = ""

    output_dir: str = ""
    structure: str = STRUCTURE_SINGLE
    overwrite: bool = False  # never true by default; duplicates get a number

    def bit_depth_for_format(self) -> int:
        if self.format == "TIFF":
            return 16 if int(self.tiff_bit_depth) >= 16 else 8
        if self.format == "PNG":
            return 16 if int(self.png_bit_depth) >= 16 else 8
        if self.format == "AVIF":
            return 12 if int(self.avif_bit_depth) >= 12 else (
                10 if int(self.avif_bit_depth) >= 10 else 8)
        return 8

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "OutputSettings":
        if not data:
            return cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def copy(self) -> "OutputSettings":
        return OutputSettings(**self.to_dict())

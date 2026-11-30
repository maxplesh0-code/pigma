"""Input and output format tables."""
from __future__ import annotations

RAW_EXTENSIONS = {
    ".arw", ".srf", ".sr2",            # Sony
    ".cr2", ".cr3", ".crw",            # Canon
    ".nef", ".nrw",                    # Nikon
    ".raf",                            # Fujifilm
    ".rw2", ".raw",                    # Panasonic
    ".orf",                            # Olympus
    ".dng",                            # Adobe / generic
    ".pef", ".ptx",                    # Pentax
    ".rwl",                            # Leica
    ".erf",                            # Epson
    ".mrw",                            # Minolta
    ".iiq",                            # Phase One
    ".3fr", ".fff",                    # Hasselblad
    ".mef",                            # Mamiya
    ".mos",                            # Leaf
    ".dcr", ".kdc",                    # Kodak
    ".x3f",                            # Sigma
    ".srw",                            # Samsung
    ".gpr",                            # GoPro
}

STANDARD_EXTENSIONS = {
    ".jpg", ".jpeg", ".jpe", ".jfif",
    ".png",
    ".webp",
    ".avif",
    ".tif", ".tiff",
    ".bmp", ".dib",
    ".gif",
    ".ppm", ".pgm",
    ".ico",
}

ALL_EXTENSIONS = RAW_EXTENSIONS | STANDARD_EXTENSIONS

# Output format id -> (label, file extension)
OUTPUT_FORMATS = {
    "JPEG": ("JPEG", ".jpg"),
    "PNG": ("PNG", ".png"),
    "WEBP": ("WEBP", ".webp"),
    "AVIF": ("AVIF", ".avif"),
    "TIFF": ("TIFF", ".tif"),
    "BMP": ("BMP", ".bmp"),
}

#: Formats able to store more than 8 bits per channel.
HIGH_BIT_DEPTH_FORMATS = {"TIFF", "PNG", "AVIF"}

#: Formats able to store an alpha channel.
ALPHA_FORMATS = {"PNG", "WEBP", "TIFF", "AVIF"}

TIFF_COMPRESSIONS = ["none", "lzw", "deflate", "packbits", "jpeg"]
JPEG_SUBSAMPLING = {"4:4:4": 0, "4:2:2": 1, "4:2:0": 2}


def extension_filter_string() -> str:
    """Qt file dialog filter covering every supported input format."""
    raw = " ".join(sorted("*" + e for e in RAW_EXTENSIONS))
    std = " ".join(sorted("*" + e for e in STANDARD_EXTENSIONS))
    every = " ".join(sorted("*" + e for e in ALL_EXTENSIONS))
    return (
        f"All supported images ({every});;"
        f"RAW photos ({raw});;"
        f"Standard images ({std});;"
        "All files (*)"
    )


def is_raw(path: str) -> bool:
    import os
    return os.path.splitext(path)[1].lower() in RAW_EXTENSIONS


def is_supported(path: str) -> bool:
    import os
    return os.path.splitext(path)[1].lower() in ALL_EXTENSIONS


def output_extension(fmt: str) -> str:
    return OUTPUT_FORMATS[fmt][1]

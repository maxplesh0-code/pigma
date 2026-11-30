"""Shared fixtures. Test images are generated, so no binaries live in the repo."""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.fixtures.make_dng import write_dng  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    """One QApplication for the whole run. Qt allows only a single instance."""
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="session")
def raw_file(tmp_path_factory) -> str:
    """A small, valid uncompressed DNG that LibRaw can develop."""
    folder = tmp_path_factory.mktemp("raw")
    return write_dng(str(folder / "DSC01234.dng"), 160, 120)


@pytest.fixture(scope="session")
def jpeg_file(tmp_path_factory) -> str:
    """A JPEG carrying a full set of EXIF tags."""
    import piexif
    from PIL import Image

    folder = tmp_path_factory.mktemp("jpeg")
    path = str(folder / "photo.jpg")
    pixels = (np.random.default_rng(3).random((120, 160, 3)) * 200 + 20).astype("uint8")
    exif = {
        "0th": {
            piexif.ImageIFD.Make: b"Canon",
            piexif.ImageIFD.Model: b"EOS R6",
            piexif.ImageIFD.Orientation: 1,
        },
        "Exif": {
            piexif.ExifIFD.ISOSpeedRatings: 400,
            piexif.ExifIFD.ExposureTime: (1, 125),
            piexif.ExifIFD.FNumber: (40, 10),
            piexif.ExifIFD.FocalLength: (50, 1),
            piexif.ExifIFD.DateTimeOriginal: b"2023:08:09 10:11:12",
            piexif.ExifIFD.LensModel: b"RF 50mm F1.8 STM",
        },
        "GPS": {
            piexif.GPSIFD.GPSLatitudeRef: b"N",
            piexif.GPSIFD.GPSLatitude: ((52, 1), (22, 1), (0, 1)),
            piexif.GPSIFD.GPSLongitudeRef: b"E",
            piexif.GPSIFD.GPSLongitude: ((4, 1), (53, 1), (0, 1)),
        },
        "1st": {},
        "thumbnail": None,
    }
    Image.fromarray(pixels).save(path, quality=95, exif=piexif.dump(exif))
    return path


@pytest.fixture(scope="session")
def png_with_alpha(tmp_path_factory) -> str:
    from PIL import Image

    folder = tmp_path_factory.mktemp("png")
    path = str(folder / "logo.png")
    pixels = np.zeros((64, 64, 4), dtype="uint8")
    pixels[:, :, 0] = 220
    pixels[:, :, 3] = 128
    Image.fromarray(pixels, "RGBA").save(path)
    return path


@pytest.fixture(scope="session")
def broken_file(tmp_path_factory) -> str:
    folder = tmp_path_factory.mktemp("broken")
    path = folder / "not_really.jpg"
    path.write_bytes(b"this is not an image")
    return str(path)


@pytest.fixture
def image_folder(tmp_path, raw_file, jpeg_file) -> str:
    """A folder tree with RAW and standard images, for folder import tests."""
    import shutil

    root = tmp_path / "shoot"
    (root / "day1").mkdir(parents=True)
    (root / "day2" / "selects").mkdir(parents=True)
    for index in range(3):
        shutil.copy(raw_file, root / "day1" / f"raw_{index}.dng")
    for index in range(2):
        shutil.copy(jpeg_file, root / "day2" / f"jpeg_{index}.jpg")
    shutil.copy(jpeg_file, root / "day2" / "selects" / "pick.jpg")
    (root / "notes.txt").write_text("not an image")
    return str(root)

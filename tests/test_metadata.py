"""Metadata reading and preservation."""
from __future__ import annotations

import pytest
from PIL import Image

from rawconverter.image_converter.converter import ConversionRequest, convert
from rawconverter.image_converter.output_settings import OutputSettings
from rawconverter.metadata.reader import human_size, read_info
from rawconverter.metadata.writer import (
    adapt_exif_bytes,
    build_exif_bytes,
    source_exif_bytes,
    srgb_profile_bytes,
)
from rawconverter.raw_processor.raw_params import RawSettings


def test_reads_raw_metadata(raw_file):
    info = read_info(raw_file)
    assert info.is_raw
    assert info.camera_make == "Sony"
    assert info.camera_model == "ILCE-7M3"
    assert info.lens == "FE 85mm F1.8"
    assert info.iso == 800
    assert info.shutter_speed == "1/250 s"
    assert info.aperture == "f/1.8"
    assert info.focal_length == "85 mm"
    assert info.date_taken == "2024:05:17 14:32:10"
    assert info.resolution == "160 x 120"
    assert info.file_size > 0


def test_reads_jpeg_metadata(jpeg_file):
    info = read_info(jpeg_file)
    assert not info.is_raw
    assert info.camera_make == "Canon"
    assert info.camera_model == "EOS R6"
    assert info.iso == 400
    assert info.gps is not None


def test_missing_metadata_is_not_invented(png_with_alpha):
    info = read_info(png_with_alpha)
    assert info.camera_make is None
    assert info.camera_model is None
    assert info.iso is None
    assert info.lens is None


@pytest.mark.parametrize("fmt", ["JPEG", "WEBP", "AVIF", "PNG"])
def test_raw_metadata_survives_conversion(raw_file, tmp_path, fmt):
    result = convert(ConversionRequest(
        raw_file, OutputSettings(format=fmt, output_dir=str(tmp_path),
                                 preserve_exif=True), RawSettings()))
    assert result.success, result.error
    info = read_info(result.output_path)
    assert info.camera_make == "Sony"
    assert info.camera_model == "ILCE-7M3"
    assert info.iso == 800
    assert info.date_taken == "2024:05:17 14:32:10"


def test_jpeg_metadata_survives_conversion(jpeg_file, tmp_path):
    result = convert(ConversionRequest(jpeg_file, OutputSettings(
        format="JPEG", output_dir=str(tmp_path), preserve_exif=True)))
    info = read_info(result.output_path)
    assert info.camera_make == "Canon"
    assert info.iso == 400
    assert info.shutter_speed == "1/125 s"


def test_tiff_keeps_camera_tags(raw_file, tmp_path):
    for depth in (8, 16):
        result = convert(ConversionRequest(raw_file, OutputSettings(
            format="TIFF", tiff_bit_depth=depth, output_dir=str(tmp_path),
            suffix=f"_{depth}")))
        info = read_info(result.output_path)
        assert info.camera_make == "Sony", depth
        assert info.camera_model == "ILCE-7M3", depth


def test_metadata_can_be_dropped(raw_file, tmp_path):
    result = convert(ConversionRequest(raw_file, OutputSettings(
        format="JPEG", output_dir=str(tmp_path), preserve_exif=False)))
    info = read_info(result.output_path)
    assert info.camera_make is None
    assert info.iso is None


def test_gps_is_dropped_by_default(jpeg_file, tmp_path):
    without = convert(ConversionRequest(jpeg_file, OutputSettings(
        format="JPEG", output_dir=str(tmp_path), preserve_gps=False,
        suffix="_nogps")))
    info = read_info(without.output_path)
    assert info.gps is None


def test_gps_can_be_kept(jpeg_file, tmp_path):
    with_gps = convert(ConversionRequest(jpeg_file, OutputSettings(
        format="JPEG", output_dir=str(tmp_path), preserve_gps=True,
        suffix="_gps")))
    info = read_info(with_gps.output_path)
    assert info.gps is not None


def test_icc_profile_is_embedded_for_raw(raw_file, tmp_path):
    result = convert(ConversionRequest(raw_file, OutputSettings(
        format="JPEG", output_dir=str(tmp_path), preserve_icc=True),
        RawSettings(color_space="sRGB")))
    with Image.open(result.output_path) as image:
        assert image.info.get("icc_profile")


def test_icc_profile_can_be_skipped(raw_file, tmp_path):
    result = convert(ConversionRequest(raw_file, OutputSettings(
        format="JPEG", output_dir=str(tmp_path), preserve_icc=False,
        suffix="_noicc"), RawSettings()))
    with Image.open(result.output_path) as image:
        assert not image.info.get("icc_profile")


def test_orientation_is_normalised(jpeg_file, tmp_path):
    result = convert(ConversionRequest(jpeg_file, OutputSettings(
        format="JPEG", output_dir=str(tmp_path), preserve_orientation=True)))
    info = read_info(result.output_path)
    assert info.orientation in (None, 1)


def test_exif_helpers(jpeg_file):
    raw_bytes = source_exif_bytes(jpeg_file)
    assert raw_bytes
    adapted = adapt_exif_bytes(raw_bytes, 10, 20, keep_gps=False)
    assert adapted
    built = build_exif_bytes(read_info(jpeg_file), 10, 20, software="test")
    assert built
    assert srgb_profile_bytes()


def test_human_size():
    assert human_size(512) == "512 B"
    assert human_size(2048) == "2.0 KB"
    assert human_size(5 * 1024 * 1024) == "5.0 MB"

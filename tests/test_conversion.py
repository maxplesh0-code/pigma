"""Conversion of RAW and standard images into every output format."""
from __future__ import annotations

import os

import pytest
from PIL import Image

from rawconverter.image_converter.converter import ConversionRequest, convert
from rawconverter.image_converter.encoder import to_integer
from rawconverter.image_converter.loader import ImageLoadError, load_image
from rawconverter.image_converter.output_settings import (
    OutputSettings,
    RESIZE_DIMENSIONS,
    RESIZE_LONG_EDGE,
    RESIZE_PERCENT,
)
from rawconverter.image_converter.resize import target_size
from rawconverter.raw_processor.raw_params import RawSettings

FORMATS = ["JPEG", "PNG", "WEBP", "AVIF", "TIFF", "BMP"]


@pytest.mark.parametrize("fmt", FORMATS)
def test_raw_converts_to_every_format(raw_file, tmp_path, fmt):
    settings = OutputSettings(format=fmt, output_dir=str(tmp_path))
    result = convert(ConversionRequest(raw_file, settings, RawSettings()))
    assert result.success, result.error
    assert os.path.isfile(result.output_path)
    assert result.output_size > 0
    with Image.open(result.output_path) as image:
        assert image.size == (160, 120)


@pytest.mark.parametrize("fmt", FORMATS)
def test_jpeg_converts_to_every_format(jpeg_file, tmp_path, fmt):
    settings = OutputSettings(format=fmt, output_dir=str(tmp_path))
    result = convert(ConversionRequest(jpeg_file, settings))
    assert result.success, result.error
    with Image.open(result.output_path) as image:
        assert image.size == (160, 120)


def test_original_file_is_untouched(raw_file, tmp_path):
    before = open(raw_file, "rb").read()
    settings = OutputSettings(format="JPEG", output_dir=str(tmp_path))
    assert convert(ConversionRequest(raw_file, settings)).success
    assert open(raw_file, "rb").read() == before


def test_output_never_lands_on_the_source(jpeg_file, tmp_path):
    folder = os.path.dirname(jpeg_file)
    settings = OutputSettings(format="JPEG", output_dir=folder)
    result = convert(ConversionRequest(jpeg_file, settings))
    assert result.success
    assert os.path.abspath(result.output_path) != os.path.abspath(jpeg_file)
    assert os.path.exists(jpeg_file)


def test_jpeg_quality_changes_file_size(raw_file, tmp_path):
    low = convert(ConversionRequest(raw_file, OutputSettings(
        format="JPEG", jpeg_quality=20, output_dir=str(tmp_path), suffix="_low")))
    high = convert(ConversionRequest(raw_file, OutputSettings(
        format="JPEG", jpeg_quality=98, output_dir=str(tmp_path), suffix="_high")))
    assert low.success and high.success
    assert low.output_size < high.output_size


def test_webp_lossless_is_bigger_than_lossy(raw_file, tmp_path):
    lossy = convert(ConversionRequest(raw_file, OutputSettings(
        format="WEBP", webp_quality=70, output_dir=str(tmp_path), suffix="_lossy")))
    lossless = convert(ConversionRequest(raw_file, OutputSettings(
        format="WEBP", webp_lossless=True, output_dir=str(tmp_path), suffix="_ll")))
    assert lossy.success and lossless.success
    assert lossless.output_size > lossy.output_size


def test_png_sixteen_bit_is_really_sixteen_bit(raw_file, tmp_path):
    result = convert(ConversionRequest(raw_file, OutputSettings(
        format="PNG", png_bit_depth=16, output_dir=str(tmp_path)),
        RawSettings(bit_depth=16)))
    assert result.success
    header = open(result.output_path, "rb").read(26)
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    assert header[24] == 16  # IHDR bit depth


def test_tiff_sixteen_bit_is_really_sixteen_bit(raw_file, tmp_path):
    result = convert(ConversionRequest(raw_file, OutputSettings(
        format="TIFF", tiff_bit_depth=16, output_dir=str(tmp_path)),
        RawSettings(bit_depth=16)))
    assert result.success
    with Image.open(result.output_path) as image:
        assert max(image.tag_v2.get(258)) == 16


@pytest.mark.parametrize("compression", ["none", "lzw", "deflate", "packbits"])
def test_tiff_compressions(jpeg_file, tmp_path, compression):
    result = convert(ConversionRequest(jpeg_file, OutputSettings(
        format="TIFF", tiff_compression=compression, output_dir=str(tmp_path),
        suffix="_" + compression)))
    assert result.success, result.error


@pytest.mark.parametrize("depth", [8, 10])
def test_avif_bit_depths(raw_file, tmp_path, depth):
    result = convert(ConversionRequest(raw_file, OutputSettings(
        format="AVIF", avif_bit_depth=depth, output_dir=str(tmp_path),
        suffix=f"_{depth}")))
    assert result.success, result.error


def test_alpha_is_kept_for_png_and_flattened_for_jpeg(png_with_alpha, tmp_path):
    png = convert(ConversionRequest(png_with_alpha, OutputSettings(
        format="PNG", output_dir=str(tmp_path))))
    jpeg = convert(ConversionRequest(png_with_alpha, OutputSettings(
        format="JPEG", output_dir=str(tmp_path))))
    assert png.success and jpeg.success
    with Image.open(png.output_path) as image:
        assert image.mode == "RGBA"
    with Image.open(jpeg.output_path) as image:
        assert image.mode == "RGB"


def test_resize_percentage(raw_file, tmp_path):
    result = convert(ConversionRequest(raw_file, OutputSettings(
        format="JPEG", output_dir=str(tmp_path), resize_mode=RESIZE_PERCENT,
        resize_percent=50)))
    assert (result.width, result.height) == (80, 60)


def test_resize_dimensions_keeps_aspect(raw_file, tmp_path):
    result = convert(ConversionRequest(raw_file, OutputSettings(
        format="JPEG", output_dir=str(tmp_path), resize_mode=RESIZE_DIMENSIONS,
        resize_width=80, resize_height=80)))
    assert (result.width, result.height) == (80, 60)


def test_resize_long_edge(raw_file, tmp_path):
    result = convert(ConversionRequest(raw_file, OutputSettings(
        format="JPEG", output_dir=str(tmp_path), resize_mode=RESIZE_LONG_EDGE,
        resize_long_edge=100)))
    assert max(result.width, result.height) == 100


def test_resize_does_not_enlarge_unless_allowed():
    settings = OutputSettings(resize_mode=RESIZE_PERCENT, resize_percent=200)
    assert target_size(100, 50, settings) == (100, 50)
    settings.allow_upscale = True
    assert target_size(100, 50, settings) == (200, 100)


def test_loader_handles_raw_and_standard(raw_file, jpeg_file):
    raw = load_image(raw_file, RawSettings())
    standard = load_image(jpeg_file)
    assert raw.from_raw and not standard.from_raw
    assert raw.image.shape[2] == 3
    assert standard.exif_bytes


def test_loader_rejects_rubbish(broken_file):
    with pytest.raises(ImageLoadError):
        load_image(broken_file)


def test_to_integer_scaling():
    import numpy as np
    array = np.array([[[0.0, 0.5, 1.0]]], dtype="float32")
    assert to_integer(array, 8).tolist() == [[[0, 128, 255]]]
    assert to_integer(array, 16).tolist() == [[[0, 32768, 65535]]]

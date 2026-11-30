"""Colour correction maths, automatic corrections and the optional toggle."""
from __future__ import annotations

import numpy as np
import pytest

from rawconverter.color_correction.adjustments import CONTROL_INFO, Adjustments
from rawconverter.color_correction.auto import (
    auto_color,
    auto_contrast,
    auto_exposure,
    auto_white_balance,
)
from rawconverter.color_correction.pipeline import apply_adjustments, luminance
from rawconverter.image_converter.converter import ConversionRequest, convert
from rawconverter.image_converter.output_settings import OutputSettings
from rawconverter.raw_processor.raw_params import RawSettings


@pytest.fixture
def sample() -> np.ndarray:
    rng = np.random.default_rng(11)
    return (rng.random((64, 96, 3)) * 0.6 + 0.2).astype(np.float32)


def test_neutral_adjustments_do_nothing(sample):
    assert apply_adjustments(sample, Adjustments()) is sample
    assert Adjustments().is_neutral()


def test_every_control_stays_in_range_and_leaves_input_alone(sample):
    original = sample.copy()
    for name, (_label, low, high, default, _tip) in CONTROL_INFO.items():
        for value in (low, default, high):
            adjustments = Adjustments()
            setattr(adjustments, name, value)
            result = apply_adjustments(sample, adjustments)
            assert result.dtype == np.float32
            assert result.shape == sample.shape
            assert float(result.min()) >= 0.0
            assert float(result.max()) <= 1.0
    assert np.array_equal(sample, original)


def test_exposure_direction(sample):
    brighter = apply_adjustments(sample, Adjustments(exposure=1.0))
    darker = apply_adjustments(sample, Adjustments(exposure=-1.0))
    assert brighter.mean() > sample.mean() > darker.mean()


def test_contrast_changes_spread(sample):
    more = apply_adjustments(sample, Adjustments(contrast=60))
    less = apply_adjustments(sample, Adjustments(contrast=-60))
    assert more.std() > sample.std() > less.std()


def test_saturation_direction(sample):
    grey = apply_adjustments(sample, Adjustments(saturation=-100))
    lum = luminance(grey)[..., None]
    assert float(np.abs(grey - lum).max()) < 0.02
    vivid = apply_adjustments(sample, Adjustments(saturation=80))
    assert np.abs(vivid - luminance(vivid)[..., None]).mean() > \
        np.abs(sample - luminance(sample)[..., None]).mean()


def test_temperature_warms_and_cools(sample):
    warm = apply_adjustments(sample, Adjustments(temperature=80))
    cool = apply_adjustments(sample, Adjustments(temperature=-80))
    assert warm[:, :, 0].mean() > sample[:, :, 0].mean()
    assert cool[:, :, 2].mean() > sample[:, :, 2].mean()


def test_shadows_and_highlights(sample):
    opened = apply_adjustments(sample, Adjustments(shadows=80))
    dark_pixels = sample < 0.35
    assert opened[dark_pixels].mean() >= sample[dark_pixels].mean()
    pulled = apply_adjustments(sample, Adjustments(highlights=-80))
    bright = sample > 0.65
    assert pulled[bright].mean() <= sample[bright].mean()


def test_sharpness_and_clarity_increase_local_detail(sample):
    sharp = apply_adjustments(sample, Adjustments(sharpness=80))
    assert sharp.std() >= sample.std()
    clear = apply_adjustments(sample, Adjustments(clarity=80))
    assert clear.std() >= sample.std()


def test_alpha_is_preserved():
    rgba = np.zeros((16, 16, 4), dtype=np.float32)
    rgba[:, :, :3] = 0.5
    rgba[:, :, 3] = 0.25
    result = apply_adjustments(rgba, Adjustments(exposure=1.0))
    assert result.shape[2] == 4
    assert np.allclose(result[:, :, 3], 0.25)


def test_chunked_processing_matches_single_pass(sample):
    from rawconverter.color_correction import pipeline

    adjustments = Adjustments(exposure=0.4, contrast=20, shadows=25,
                              sharpness=50, saturation=15)
    tall = np.repeat(sample, 6, axis=0)
    original_chunk = pipeline.CHUNK_BYTES
    try:
        pipeline.CHUNK_BYTES = 1 << 30      # one pass
        whole = apply_adjustments(tall, adjustments)
        pipeline.CHUNK_BYTES = 8 << 10      # many small chunks
        chunked = apply_adjustments(tall, adjustments)
    finally:
        pipeline.CHUNK_BYTES = original_chunk
    assert np.allclose(whole, chunked, atol=1e-5)


def test_auto_exposure_hits_its_target():
    dark = np.full((64, 64, 3), 0.08, dtype=np.float32)
    adjusted = apply_adjustments(dark, auto_exposure(dark))
    assert 0.35 < float(np.median(luminance(adjusted))) < 0.55


def test_auto_white_balance_reduces_cast():
    rng = np.random.default_rng(5)
    image = (rng.random((64, 64, 3)) * 0.4 + 0.2).astype(np.float32)
    image[:, :, 2] *= 0.5
    corrected = apply_adjustments(image, auto_white_balance(image))
    before = image.reshape(-1, 3).mean(axis=0)
    after = corrected.reshape(-1, 3).mean(axis=0)
    assert after.std() < before.std()


def test_auto_contrast_and_auto_colour_produce_adjustments():
    rng = np.random.default_rng(7)
    flat = (rng.random((64, 64, 3)) * 0.2 + 0.4).astype(np.float32)
    assert not auto_contrast(flat).is_neutral()
    assert not auto_color(flat).is_neutral()


def test_correction_is_optional_during_conversion(raw_file, tmp_path):
    """The same file must convert identically when correction is switched off."""
    plain = convert(ConversionRequest(
        raw_file, OutputSettings(format="PNG", output_dir=str(tmp_path),
                                 suffix="_plain"),
        RawSettings(), Adjustments(exposure=2.0, contrast=90),
        apply_color_correction=False))
    none_at_all = convert(ConversionRequest(
        raw_file, OutputSettings(format="PNG", output_dir=str(tmp_path),
                                 suffix="_none"),
        RawSettings(), None, apply_color_correction=False))
    corrected = convert(ConversionRequest(
        raw_file, OutputSettings(format="PNG", output_dir=str(tmp_path),
                                 suffix="_corrected"),
        RawSettings(), Adjustments(exposure=2.0, contrast=90),
        apply_color_correction=True))
    assert plain.success and corrected.success and none_at_all.success
    from PIL import Image
    with Image.open(plain.output_path) as a, Image.open(none_at_all.output_path) as b, \
            Image.open(corrected.output_path) as c:
        plain_pixels = np.asarray(a.convert("RGB"))
        untouched = np.asarray(b.convert("RGB"))
        corrected_pixels = np.asarray(c.convert("RGB"))
    assert np.array_equal(plain_pixels, untouched)
    assert not np.array_equal(plain_pixels, corrected_pixels)


def test_adjustments_round_trip():
    adjustments = Adjustments(exposure=1.5, contrast=22, hue=-30)
    restored = Adjustments.from_dict(adjustments.to_dict())
    assert restored.to_dict() == adjustments.to_dict()
    restored.reset()
    assert restored.is_neutral()

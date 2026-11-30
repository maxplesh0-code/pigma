"""RAW decoding through LibRaw."""
from __future__ import annotations

import numpy as np
import pytest

from rawconverter.formats import is_raw, is_supported
from rawconverter.raw_processor.decoder import (
    RawDecodeError,
    build_params,
    decode,
    raw_dimensions,
)
from rawconverter.raw_processor.raw_params import RawSettings


def test_raw_extensions_recognised():
    assert is_raw("DSC01234.ARW")
    assert is_raw("photo.arw")
    assert is_raw("IMG_0001.CR3")
    assert is_raw("DSC_0001.NEF")
    assert is_raw("P1000123.RW2")
    assert is_raw("DSCF0001.RAF")
    assert is_raw("PA010001.ORF")
    assert is_raw("IMGP0001.PEF")
    assert is_raw("scene.dng")
    assert not is_raw("photo.jpg")
    assert is_supported("photo.jpg") and is_supported("photo.ARW")
    assert not is_supported("notes.txt")


def test_decode_returns_normalised_rgb(raw_file):
    decoded = decode(raw_file, RawSettings(bit_depth=16))
    assert decoded.image.dtype == np.float32
    assert decoded.image.ndim == 3 and decoded.image.shape[2] == 3
    assert decoded.image.shape[:2] == (120, 160)
    assert 0.0 <= float(decoded.image.min())
    assert float(decoded.image.max()) <= 1.0
    assert decoded.camera_white_balance is not None


def test_decode_eight_and_sixteen_bit(raw_file):
    eight = decode(raw_file, RawSettings(bit_depth=8))
    sixteen = decode(raw_file, RawSettings(bit_depth=16))
    assert eight.bit_depth == 8 and sixteen.bit_depth == 16
    # 16 bit decoding resolves more distinct levels than 8 bit
    assert len(np.unique(sixteen.image)) > len(np.unique(eight.image))


@pytest.mark.parametrize("mode", ["camera", "auto", "custom"])
def test_white_balance_modes(raw_file, mode):
    decoded = decode(raw_file, RawSettings(white_balance=mode, wb_red=1.6, wb_blue=1.2))
    assert decoded.image.shape[:2] == (120, 160)


@pytest.mark.parametrize("algorithm", ["linear", "vng", "ppg", "ahd", "dcb"])
def test_demosaic_algorithms(raw_file, algorithm):
    decoded = decode(raw_file, RawSettings(demosaic=algorithm))
    assert decoded.image.shape[:2] == (120, 160)


@pytest.mark.parametrize("space", ["sRGB", "Adobe RGB", "ProPhoto RGB"])
def test_colour_spaces(raw_file, space):
    assert decode(raw_file, RawSettings(color_space=space)).color_space == space


def test_exposure_compensation_brightens(raw_file):
    dark = decode(raw_file, RawSettings(exposure_ev=-2.0)).image.mean()
    normal = decode(raw_file, RawSettings(exposure_ev=0.0)).image.mean()
    assert dark < normal


def test_shadow_recovery_lifts_dark_tones(raw_file):
    plain = decode(raw_file, RawSettings()).image
    lifted = decode(raw_file, RawSettings(shadow_recovery=1.0)).image
    assert lifted.mean() >= plain.mean()


def test_half_size_decode_is_smaller(raw_file):
    full = decode(raw_file, RawSettings()).image
    half = decode(raw_file, RawSettings(), half_size=True).image
    assert half.shape[0] < full.shape[0]


def test_raw_dimensions(raw_file):
    assert raw_dimensions(raw_file) == (160, 120)


def test_invalid_raw_raises(broken_file):
    with pytest.raises(RawDecodeError):
        decode(broken_file)


def test_settings_are_clamped():
    clamped = RawSettings(exposure_ev=99, wb_red=-5, demosaic="nonsense",
                          bit_depth=3, color_space="Nope").clamped()
    assert clamped.exposure_ev == 5.0
    assert clamped.wb_red == 0.1
    assert clamped.demosaic == "ahd"
    assert clamped.bit_depth == 8
    assert clamped.color_space == "sRGB"


def test_build_params_maps_settings():
    params = build_params(RawSettings(white_balance="auto", bit_depth=16))
    assert params.output_bps == 16
    assert params.use_auto_wb is True

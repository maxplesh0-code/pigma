"""Output path construction, duplicate handling and folder structures."""
from __future__ import annotations

import os

from rawconverter.image_converter.naming import (
    build_name,
    common_root_of,
    resolve_output_path,
    target_directory,
    unique_path,
)
from rawconverter.image_converter.output_settings import (
    OutputSettings,
    STRUCTURE_BY_FORMAT,
    STRUCTURE_MIRROR,
    STRUCTURE_SINGLE,
)


def test_build_name_applies_prefix_suffix_and_extension():
    settings = OutputSettings(format="WEBP", prefix="web_", suffix="_small")
    assert build_name("/photos/DSC01234.ARW", settings) == "web_DSC01234_small.webp"


def test_build_name_strips_illegal_characters():
    settings = OutputSettings(format="JPEG", prefix="a:b|", suffix="?")
    assert build_name("/photos/x.arw", settings) == "abx.jpg"


def test_unique_path_appends_numbers(tmp_path):
    first = tmp_path / "a.jpg"
    first.write_bytes(b"x")
    second = unique_path(str(first))
    assert second.endswith("a_1.jpg")
    (tmp_path / "a_1.jpg").write_bytes(b"x")
    assert unique_path(str(first)).endswith("a_2.jpg")


def test_unique_path_respects_reserved_names(tmp_path):
    target = str(tmp_path / "b.jpg")
    assert unique_path(target, {target}).endswith("b_1.jpg")


def test_resolve_never_overwrites(tmp_path):
    source = tmp_path / "src.jpg"
    source.write_bytes(b"x")
    settings = OutputSettings(format="JPEG", output_dir=str(tmp_path))
    first = resolve_output_path(str(source), settings)
    open(first, "wb").write(b"x")
    second = resolve_output_path(str(source), settings)
    assert first != second


def test_resolve_never_returns_the_source(tmp_path):
    source = tmp_path / "same.jpg"
    source.write_bytes(b"x")
    settings = OutputSettings(format="JPEG", output_dir=str(tmp_path))
    assert resolve_output_path(str(source), settings) != str(source)


def test_structure_single(tmp_path):
    settings = OutputSettings(output_dir=str(tmp_path), structure=STRUCTURE_SINGLE)
    assert target_directory("/a/b/c.jpg", settings) == str(tmp_path)


def test_structure_by_format(tmp_path):
    settings = OutputSettings(output_dir=str(tmp_path), structure=STRUCTURE_BY_FORMAT,
                              format="WEBP")
    assert target_directory("/a/b/c.jpg", settings) == os.path.join(str(tmp_path), "WEBP")


def test_structure_mirror_keeps_subfolders(tmp_path):
    root = tmp_path / "in"
    (root / "day1" / "raw").mkdir(parents=True)
    source = root / "day1" / "raw" / "x.arw"
    source.write_bytes(b"x")
    settings = OutputSettings(output_dir=str(tmp_path / "out"),
                              structure=STRUCTURE_MIRROR)
    directory = target_directory(str(source), settings, str(root))
    assert directory == os.path.join(str(tmp_path / "out"), "day1", "raw")


def test_common_root(tmp_path):
    paths = [str(tmp_path / "a" / "1.jpg"), str(tmp_path / "a" / "b" / "2.jpg")]
    assert common_root_of(paths) == os.path.join(str(tmp_path), "a")
    assert common_root_of([]) is None


def test_overwrite_flag_allows_reuse(tmp_path):
    source = tmp_path / "s.jpg"
    source.write_bytes(b"x")
    settings = OutputSettings(format="JPEG", output_dir=str(tmp_path), overwrite=True)
    first = resolve_output_path(str(source), settings)
    open(first, "wb").write(b"x")
    assert resolve_output_path(str(source), settings) == first

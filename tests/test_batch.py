"""Batch processing, cancellation, pause and error handling."""
from __future__ import annotations

import os
import shutil
import time

import pytest
from PySide6.QtCore import QEventLoop, QTimer

from rawconverter.image_converter.converter import ConversionRequest, convert
from rawconverter.image_converter.naming import resolve_output_path
from rawconverter.image_converter.output_settings import OutputSettings
from rawconverter.workers.batch import BatchRunner
from rawconverter.workers.scanner import walk_folder


@pytest.fixture
def app(qapp):
    return qapp


def _requests(sources, folder, fmt="JPEG"):
    settings = OutputSettings(format=fmt, output_dir=str(folder))
    taken: set = set()
    requests = []
    for source in sources:
        destination = resolve_output_path(source, settings, None, taken)
        taken.add(destination)
        requests.append(ConversionRequest(source, settings, destination=destination))
    return requests


def _run(app, runner: BatchRunner, requests, parallel=2, after=None, timeout=60000):
    loop = QEventLoop()
    summary = {}

    def finished(result):
        summary.update(result)
        loop.quit()

    runner.finished.connect(finished)
    QTimer.singleShot(timeout, loop.quit)
    runner.start(requests, parallel=parallel)
    if after:
        QTimer.singleShot(0, after)
    loop.exec()
    runner.wait(10000)
    return summary


def test_folder_walk_finds_images_recursively(image_folder):
    found = list(walk_folder(image_folder, recursive=True))
    assert len(found) == 6
    assert all(not path.endswith(".txt") for path in found)
    flat = list(walk_folder(image_folder, recursive=False))
    assert flat == []


def test_batch_converts_everything(app, image_folder, tmp_path):
    sources = list(walk_folder(image_folder))
    output = tmp_path / "out"
    runner = BatchRunner()
    summary = _run(app, runner, _requests(sources, output))
    assert summary["total"] == len(sources)
    assert summary["succeeded"] == len(sources)
    assert summary["failed"] == 0
    assert len(os.listdir(output)) == len(sources)


def test_batch_keeps_going_after_a_failure(app, image_folder, broken_file, tmp_path):
    sources = list(walk_folder(image_folder))
    bad = str(tmp_path / "bad.jpg")
    shutil.copy(broken_file, bad)
    missing = str(tmp_path / "gone.jpg")
    output = tmp_path / "out"
    runner = BatchRunner()
    summary = _run(app, runner, _requests([bad, missing] + sources, output))
    assert summary["succeeded"] == len(sources)
    assert summary["failed"] == 2
    errors = [r.error for r in runner.results if not r.success]
    assert all(error for error in errors)


def test_mixed_raw_and_standard(app, raw_file, jpeg_file, png_with_alpha, tmp_path):
    runner = BatchRunner()
    summary = _run(app, runner, _requests([raw_file, jpeg_file, png_with_alpha],
                                          tmp_path / "out", fmt="WEBP"))
    assert summary["succeeded"] == 3


def test_cancellation_marks_remaining_files(app, raw_file, tmp_path):
    sources = []
    for index in range(12):
        target = tmp_path / f"copy_{index}.dng"
        shutil.copy(raw_file, target)
        sources.append(str(target))
    output = tmp_path / "out"
    runner = BatchRunner()
    summary = _run(app, runner, _requests(sources, output), parallel=1,
                   after=runner.cancel)
    assert summary["cancel_requested"] is True
    assert summary["total"] == 12
    assert summary["cancelled"] >= 1
    assert summary["succeeded"] + summary["cancelled"] + summary["failed"] == 12


def test_pause_and_resume(app, raw_file, tmp_path):
    sources = []
    for index in range(6):
        target = tmp_path / f"p_{index}.dng"
        shutil.copy(raw_file, target)
        sources.append(str(target))
    runner = BatchRunner()
    states = []
    runner.paused_changed.connect(states.append)

    def pause_then_resume():
        runner.pause()
        QTimer.singleShot(60, runner.resume)

    summary = _run(app, runner, _requests(sources, tmp_path / "paused"),
                   parallel=1, after=pause_then_resume)
    assert states[:2] == [True, False]
    assert summary["succeeded"] == 6


def test_no_duplicate_outputs_in_one_batch(app, raw_file, tmp_path):
    """Two sources with the same stem must not land on the same output file."""
    folder_a = tmp_path / "a"
    folder_b = tmp_path / "b"
    folder_a.mkdir()
    folder_b.mkdir()
    shutil.copy(raw_file, folder_a / "same.dng")
    shutil.copy(raw_file, folder_b / "same.dng")
    sources = [str(folder_a / "same.dng"), str(folder_b / "same.dng")]
    output = tmp_path / "out"
    runner = BatchRunner()
    summary = _run(app, runner, _requests(sources, output))
    assert summary["succeeded"] == 2
    assert len(os.listdir(output)) == 2


def test_progress_and_speed_reported(app, raw_file, tmp_path):
    sources = []
    for index in range(4):
        target = tmp_path / f"s_{index}.dng"
        shutil.copy(raw_file, target)
        sources.append(str(target))
    runner = BatchRunner()
    progress = []
    runner.progress.connect(lambda done, total: progress.append((done, total)))
    summary = _run(app, runner, _requests(sources, tmp_path / "out2"))
    assert progress[-1] == (4, 4)
    assert summary["seconds"] > 0
    assert runner.speed() >= 0


def test_convert_reports_missing_file(tmp_path):
    result = convert(ConversionRequest(str(tmp_path / "nope.arw"),
                                       OutputSettings(output_dir=str(tmp_path))))
    assert not result.success
    assert "no longer exists" in result.error


def test_convert_reports_unreadable_file(broken_file, tmp_path):
    result = convert(ConversionRequest(broken_file,
                                       OutputSettings(output_dir=str(tmp_path))))
    assert not result.success
    assert result.error


def test_cancel_callback_stops_work(raw_file, tmp_path):
    result = convert(ConversionRequest(raw_file,
                                       OutputSettings(output_dir=str(tmp_path))),
                     should_cancel=lambda: True)
    assert not result.success
    assert result.error == "Cancelled"
    assert not os.listdir(tmp_path)


def test_progress_callback_runs(raw_file, tmp_path):
    seen = []
    convert(ConversionRequest(raw_file, OutputSettings(output_dir=str(tmp_path))),
            progress=seen.append)
    assert seen and seen[-1] == 1.0
    assert all(0.0 <= value <= 1.0 for value in seen)

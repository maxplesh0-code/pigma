"""Queue model, filtering and the main window workflow, run headless."""
from __future__ import annotations

import os
import shutil
import time

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from rawconverter.queue_item import Status  # noqa: E402
from rawconverter.settings.settings import AppSettings  # noqa: E402
from rawconverter.widgets.queue_model import (  # noqa: E402
    COL_OUTPUT,
    COL_STATUS,
    FILTER_CONVERTED,
    FILTER_FAILED,
    FILTER_NOT_CONVERTED,
    FILTER_RAW,
    FILTER_STANDARD,
    QueueFilterProxy,
    QueueModel,
)


class MemoryStore:
    """Stand in for QSettings so tests never touch the real user settings."""

    def __init__(self):
        self.data = {}

    def value(self, key, default=None):
        return self.data.get(key, default)

    def setValue(self, key, value):
        self.data[key] = value

    def sync(self):
        pass


@pytest.fixture
def settings():
    return AppSettings(MemoryStore())


def pump(app, seconds: float = 0.3) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def wait_for(app, predicate, timeout: float = 30.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return False


# -- model ----------------------------------------------------------------
def test_model_skips_duplicates(qapp, raw_file, jpeg_file):
    model = QueueModel()
    assert model.add_paths([raw_file, jpeg_file, raw_file]) == 2
    assert model.add_paths([raw_file]) == 0
    assert model.rowCount() == 2


def test_model_reports_counts_and_summary(qapp, raw_file, jpeg_file):
    model = QueueModel()
    model.add_paths([raw_file, jpeg_file])
    counts = model.counts()
    assert counts["total"] == 2 and counts["raw"] == 1
    assert "2 images" in model.summary_text()
    assert model.total_size() > 0


def test_status_text_includes_a_symbol(qapp, raw_file):
    model = QueueModel()
    model.add_paths([raw_file])
    model.set_status(raw_file, Status.FAILED, error="broken")
    text = model.data(model.index(0, COL_STATUS), Qt.DisplayRole)
    assert "Failed" in text and text.split()[0] == "!"


def test_output_column_follows_default_and_override(qapp, raw_file):
    model = QueueModel()
    model.add_paths([raw_file])
    model.set_default_format("WEBP")
    assert model.data(model.index(0, COL_OUTPUT), Qt.DisplayRole) == "WEBP"
    model.set_output_format([0], "PNG")
    assert model.data(model.index(0, COL_OUTPUT), Qt.DisplayRole) == "PNG"
    model.set_output_format([0], None)
    assert model.data(model.index(0, COL_OUTPUT), Qt.DisplayRole) == "WEBP"


def test_filters_and_search(qapp, raw_file, jpeg_file):
    model = QueueModel()
    model.add_paths([raw_file, jpeg_file])
    proxy = QueueFilterProxy()
    proxy.setSourceModel(model)
    assert proxy.rowCount() == 2
    proxy.set_filter(FILTER_RAW)
    assert proxy.rowCount() == 1
    proxy.set_filter(FILTER_STANDARD)
    assert proxy.rowCount() == 1
    proxy.set_filter(FILTER_NOT_CONVERTED)
    assert proxy.rowCount() == 2
    model.set_status(raw_file, Status.COMPLETED)
    proxy.set_filter(FILTER_CONVERTED)
    assert proxy.rowCount() == 1
    model.set_status(jpeg_file, Status.FAILED)
    proxy.set_filter(FILTER_FAILED)
    assert proxy.rowCount() == 1
    proxy.set_filter("All files")
    proxy.set_search(os.path.basename(raw_file)[:4])
    assert proxy.rowCount() == 1
    proxy.set_search("")
    assert proxy.rowCount() == 2


def test_remove_and_clear(qapp, raw_file, jpeg_file):
    model = QueueModel()
    model.add_paths([raw_file, jpeg_file])
    model.set_status(raw_file, Status.COMPLETED)
    assert model.remove_by_status({Status.COMPLETED}) == 1
    assert model.rowCount() == 1
    model.clear()
    assert model.rowCount() == 0


# -- main window ----------------------------------------------------------
@pytest.fixture
def window(qapp, settings, tmp_path, monkeypatch):
    from rawconverter.ui.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.Close)
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.Yes))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: None))
    window = MainWindow(settings)
    window.output_panel.set_output_dir(str(tmp_path / "converted"))
    window.resize(1200, 800)
    window.show()
    yield window
    window.loaders.shutdown()
    window.close()


def test_window_imports_a_folder(qapp, window, image_folder):
    window.import_paths([image_folder])
    assert wait_for(qapp, lambda: window.model.rowCount() == 6)
    assert window.model.counts()["raw"] == 3
    assert "6 images" in window.queue_summary.text()


def test_window_ignores_duplicate_imports(qapp, window, image_folder):
    window.import_paths([image_folder])
    assert wait_for(qapp, lambda: window.model.rowCount() == 6)
    window.import_paths([image_folder])
    pump(qapp, 0.6)
    assert window.model.rowCount() == 6


def test_window_previews_a_raw_file(qapp, window, raw_file):
    window.import_paths([raw_file])
    assert wait_for(qapp, lambda: window.model.rowCount() == 1)
    window.view.select_path(raw_file)
    assert wait_for(qapp, window.preview_panel.has_image)
    assert window.preview_panel._original is not None
    assert wait_for(qapp, lambda: "160 x 120" in window.preview_panel.info_label.text())
    text = window.preview_panel.info_label.text()
    assert "ILCE-7M3" in text and "FE 85mm F1.8" in text


def test_preview_fills_the_view_after_a_message(qapp, window, raw_file):
    """A status message must not leave the view fitted to the message size."""
    window.import_paths([raw_file])
    assert wait_for(qapp, lambda: window.model.rowCount() == 1)
    window.preview_panel.show_message("Developing preview...")
    window.view.select_path(raw_file)
    assert wait_for(qapp, window.preview_panel.has_image)
    pump(qapp, 0.4)
    view = window.preview_panel.view
    rectangle = view.sceneRect()
    assert (rectangle.width(), rectangle.height()) == (160, 120)
    top_left = view.mapFromScene(0, 0)
    bottom_right = view.mapFromScene(160, 120)
    drawn_width = bottom_right.x() - top_left.x()
    assert drawn_width > view.viewport().width() * 0.8


def test_before_and_after_preview(qapp, window, raw_file):
    window.import_paths([raw_file])
    assert wait_for(qapp, lambda: window.model.rowCount() == 1)
    window.view.select_path(raw_file)
    assert wait_for(qapp, window.preview_panel.has_image)
    window.edit_panel.set_apply_enabled(True)
    window._on_auto_requested("colour")
    assert wait_for(qapp, lambda: not window.edit_panel.adjustments().is_neutral())
    pump(qapp, 0.5)
    single = window.preview_panel.view.scene().sceneRect().width()
    single_zoom = window.preview_panel._zoom
    window.preview_panel.compare_check.setChecked(True)
    pump(qapp, 0.2)
    assert window.preview_panel.view.scene().sceneRect().width() > single
    # both images must fit, so the view zooms out rather than keeping the zoom
    assert window.preview_panel._zoom < single_zoom
    window.preview_panel.compare_check.setChecked(False)
    window.preview_panel.original_check.setChecked(True)
    pump(qapp, 0.2)
    assert window.preview_panel.view.scene().sceneRect().width() == single


def test_window_converts_everything(qapp, window, image_folder, tmp_path):
    window.import_paths([image_folder])
    assert wait_for(qapp, lambda: window.model.rowCount() == 6)
    window.convert_all()
    assert wait_for(qapp, lambda: not window.batch.running, 90)
    pump(qapp, 0.3)
    assert window.model.counts()[Status.COMPLETED] == 6
    assert len(os.listdir(tmp_path / "converted")) == 6
    assert window.overall_progress.value() == 100


def test_per_file_format_override(qapp, window, image_folder):
    window.import_paths([image_folder])
    assert wait_for(qapp, lambda: window.model.rowCount() == 6)
    target = window.model.items[0].path
    window._change_format([target], "PNG")
    window.convert_paths([target])
    assert wait_for(qapp, lambda: not window.batch.running, 60)
    pump(qapp, 0.2)
    item = window.model.item_for_path(target)
    assert item.status == Status.COMPLETED
    assert item.output_path.endswith(".png")


def test_mirrored_output_structure(qapp, window, image_folder, tmp_path):
    window.import_paths([image_folder])
    assert wait_for(qapp, lambda: window.model.rowCount() == 6)
    window.output_panel.structure_combo.setCurrentIndex(1)   # preserve structure
    pump(qapp, 0.2)
    window.convert_all()
    assert wait_for(qapp, lambda: not window.batch.running, 90)
    pump(qapp, 0.3)
    produced = [os.path.relpath(os.path.join(root, name), tmp_path / "converted")
                for root, _dirs, files in os.walk(tmp_path / "converted")
                for name in files]
    assert any(os.path.join("day1") in path for path in produced)
    assert any(os.path.join("day2", "selects") in path for path in produced)


def test_resize_and_rename_through_the_ui(qapp, window, raw_file, tmp_path):
    window.import_paths([raw_file])
    assert wait_for(qapp, lambda: window.model.rowCount() == 1)
    window.output_panel.resize_combo.setCurrentIndex(1)       # percentage
    window.output_panel.resize_percent.setValue(50)
    window.output_panel.prefix_edit.setText("web_")
    window.output_panel.suffix_edit.setText("_half")
    pump(qapp, 0.2)
    window.convert_all()
    assert wait_for(qapp, lambda: not window.batch.running, 60)
    pump(qapp, 0.2)
    item = window.model.item_for_path(raw_file)
    assert os.path.basename(item.output_path).startswith("web_")
    assert os.path.basename(item.output_path).endswith("_half.jpg")
    from PIL import Image
    with Image.open(item.output_path) as image:
        assert image.size == (80, 60)


def test_failed_file_is_reported_and_batch_continues(qapp, window, raw_file,
                                                     broken_file, tmp_path):
    bad = str(tmp_path / "bad.jpg")
    shutil.copy(broken_file, bad)
    window.import_paths([raw_file, bad])
    assert wait_for(qapp, lambda: window.model.rowCount() == 2)
    window.convert_all()
    assert wait_for(qapp, lambda: not window.batch.running, 60)
    pump(qapp, 0.3)
    counts = window.model.counts()
    assert counts[Status.COMPLETED] == 1
    assert counts[Status.FAILED] == 1
    failed = window.model.item_for_path(bad)
    assert failed.error


def test_cancel_stops_the_batch(qapp, window, raw_file, tmp_path):
    sources = []
    for index in range(10):
        target = tmp_path / f"c_{index}.dng"
        shutil.copy(raw_file, target)
        sources.append(str(target))
    window.import_paths(sources)
    assert wait_for(qapp, lambda: window.model.rowCount() == 10)
    window.convert_all()
    window.cancel_conversion()
    assert wait_for(qapp, lambda: not window.batch.running, 60)
    pump(qapp, 0.3)
    counts = window.model.counts()
    assert counts[Status.CANCELLED] >= 1
    assert counts[Status.PROCESSING] == 0


def test_history_records_conversions(qapp, window, raw_file):
    window.import_paths([raw_file])
    assert wait_for(qapp, lambda: window.model.rowCount() == 1)
    window.convert_all()
    assert wait_for(qapp, lambda: not window.batch.running, 60)
    pump(qapp, 0.2)
    assert window._history
    assert window._history[-1]["result"] == "Completed"


def test_theme_switching(qapp, window):
    window.set_theme("dark")
    assert window.theme_name == "dark"
    window.set_theme("light")
    assert window.theme_name == "light"


def test_settings_round_trip(qapp, settings):
    from rawconverter.ui.settings_dialog import SettingsDialog

    dialog = SettingsDialog(settings)
    dialog.format_combo.setCurrentIndex(dialog.format_combo.findData("PNG"))
    dialog.parallel_spin.setValue(4)
    dialog.jpeg_quality.setValue(77)
    dialog.apply_correction.setChecked(True)
    dialog.apply()
    assert settings.output_settings().format == "PNG"
    assert settings.output_settings().jpeg_quality == 77
    assert settings.parallel_limit == 4
    assert settings.apply_color_correction is True


def test_image_information_dialog(qapp, raw_file):
    from rawconverter.metadata.reader import read_info
    from rawconverter.ui.info_dialog import InfoDialog

    dialog = InfoDialog(read_info(raw_file))
    labels = [dialog.table.item(row, 0).text()
              for row in range(dialog.table.rowCount())]
    assert "Camera model" in labels
    assert "ISO" in labels
    assert "Dimensions" in labels


def test_output_panel_round_trip(qapp):
    from rawconverter.image_converter.output_settings import OutputSettings
    from rawconverter.widgets.output_panel import OutputPanel

    panel = OutputPanel()
    original = OutputSettings(format="AVIF", avif_quality=55, avif_bit_depth=10,
                              preserve_gps=True, prefix="p_", suffix="_s",
                              resize_mode="long_edge", resize_long_edge=1500)
    panel.set_settings(original)
    restored = panel.settings()
    for field in ("format", "avif_quality", "avif_bit_depth", "preserve_gps",
                  "prefix", "suffix", "resize_mode", "resize_long_edge"):
        assert getattr(restored, field) == getattr(original, field), field


def test_edit_panel_undo_redo(qapp):
    from rawconverter.widgets.edit_panel import EditPanel

    panel = EditPanel()
    panel._rows["contrast"].spin.setValue(35)
    assert panel.adjustments().contrast == 35
    panel.undo()
    assert panel.adjustments().contrast == 0
    panel.redo()
    assert panel.adjustments().contrast == 35
    panel.reset_all()
    assert panel.adjustments().is_neutral()

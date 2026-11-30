"""Persistent application settings, stored with QSettings (registry on Windows)."""
from __future__ import annotations

import json
import logging
import os

from .. import ORG_NAME, APP_NAME
from ..color_correction.adjustments import Adjustments
from ..image_converter.output_settings import OutputSettings
from ..raw_processor.raw_params import RawSettings

log = logging.getLogger(__name__)

THEME_SYSTEM = "system"
THEME_LIGHT = "light"
THEME_DARK = "dark"
THEMES = [THEME_SYSTEM, THEME_LIGHT, THEME_DARK]
THEME_LABELS = {THEME_SYSTEM: "Follow Windows", THEME_LIGHT: "Light", THEME_DARK: "Dark"}

THUMBNAIL_SIZES = [48, 64, 96, 128, 160]


def default_output_dir() -> str:
    pictures = os.path.join(os.path.expanduser("~"), "Pictures")
    base = pictures if os.path.isdir(pictures) else os.path.expanduser("~")
    return os.path.join(base, "Converted")


class AppSettings:
    """Thin, typed wrapper over QSettings. Everything has a sensible default."""

    def __init__(self, store=None):
        if store is None:
            from PySide6.QtCore import QSettings
            store = QSettings(ORG_NAME, APP_NAME)
        self._store = store

    # -- raw access ---------------------------------------------------------
    def _get(self, key: str, default):
        value = self._store.value(key, None)
        if value is None:
            return default
        if isinstance(default, bool):
            if isinstance(value, bool):
                return value
            return str(value).lower() in ("1", "true", "yes")
        if isinstance(default, int):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default
        if isinstance(default, float):
            try:
                return float(value)
            except (TypeError, ValueError):
                return default
        return value

    def _get_json(self, key: str, default: dict) -> dict:
        text = self._store.value(key, None)
        if not text:
            return dict(default)
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else dict(default)
        except (TypeError, ValueError):
            return dict(default)

    def set(self, key: str, value) -> None:
        self._store.setValue(key, value)

    def set_json(self, key: str, value: dict) -> None:
        self._store.setValue(key, json.dumps(value))

    def sync(self) -> None:
        try:
            self._store.sync()
        except Exception as exc:  # pragma: no cover
            log.debug("Could not write settings: %s", exc)

    # -- typed properties ---------------------------------------------------
    @property
    def theme(self) -> str:
        value = str(self._get("ui/theme", THEME_SYSTEM))
        return value if value in THEMES else THEME_SYSTEM

    @theme.setter
    def theme(self, value: str) -> None:
        self.set("ui/theme", value if value in THEMES else THEME_SYSTEM)

    @property
    def thumbnail_size(self) -> int:
        size = int(self._get("ui/thumbnail_size", 64))
        return size if size in THUMBNAIL_SIZES else 64

    @thumbnail_size.setter
    def thumbnail_size(self, value: int) -> None:
        self.set("ui/thumbnail_size", int(value))

    @property
    def remember_geometry(self) -> bool:
        return bool(self._get("ui/remember_geometry", True))

    @remember_geometry.setter
    def remember_geometry(self, value: bool) -> None:
        self.set("ui/remember_geometry", bool(value))

    @property
    def parallel_limit(self) -> int:
        return max(1, min(32, int(self._get("performance/parallel_limit", 0)) or recommended_workers()))

    @parallel_limit.setter
    def parallel_limit(self, value: int) -> None:
        self.set("performance/parallel_limit", max(1, min(32, int(value))))

    @property
    def apply_color_correction(self) -> bool:
        return bool(self._get("editing/apply_color_correction", False))

    @apply_color_correction.setter
    def apply_color_correction(self, value: bool) -> None:
        self.set("editing/apply_color_correction", bool(value))

    @property
    def last_input_dir(self) -> str:
        return str(self._get("paths/last_input", os.path.expanduser("~")))

    @last_input_dir.setter
    def last_input_dir(self, value: str) -> None:
        self.set("paths/last_input", value)

    def output_settings(self) -> OutputSettings:
        defaults = OutputSettings().to_dict()
        defaults["output_dir"] = default_output_dir()
        return OutputSettings.from_dict(self._get_json("output/settings", defaults))

    def save_output_settings(self, settings: OutputSettings) -> None:
        self.set_json("output/settings", settings.to_dict())

    def raw_settings(self) -> RawSettings:
        return RawSettings.from_dict(self._get_json("raw/settings", RawSettings().to_dict()))

    def save_raw_settings(self, settings: RawSettings) -> None:
        self.set_json("raw/settings", settings.to_dict())

    def adjustments(self) -> Adjustments:
        return Adjustments.from_dict(self._get_json("editing/adjustments", Adjustments().to_dict()))

    def save_adjustments(self, adjustments: Adjustments) -> None:
        self.set_json("editing/adjustments", adjustments.to_dict())

    # -- window state -------------------------------------------------------
    def geometry(self):
        return self._store.value("ui/geometry", None)

    def save_geometry(self, data) -> None:
        self.set("ui/geometry", data)

    def window_state(self):
        return self._store.value("ui/window_state", None)

    def save_window_state(self, data) -> None:
        self.set("ui/window_state", data)

    def history(self) -> list:
        text = self._store.value("history/entries", None)
        if not text:
            return []
        try:
            data = json.loads(text)
            return data if isinstance(data, list) else []
        except (TypeError, ValueError):
            return []

    def save_history(self, entries: list) -> None:
        self.set("history/entries", json.dumps(entries[-500:]))


def recommended_workers() -> int:
    """Parallel limit that suits the machine, bounded for RAM safety."""
    try:
        cores = os.cpu_count() or 2
    except Exception:
        cores = 2
    workers = max(1, min(8, cores - 1 if cores > 2 else 1))
    total_ram = _total_ram_gb()
    if total_ram:
        # Developing a 24 MP RAW with colour correction peaks near 1 GB, so
        # allow one worker per 3 GB of installed memory.
        workers = max(1, min(workers, int(total_ram // 3)))
    return workers


def _total_ram_gb() -> float | None:
    try:
        if hasattr(os, "sysconf") and "SC_PAGE_SIZE" in os.sysconf_names:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            return pages * page_size / (1024 ** 3)
    except (OSError, ValueError, AttributeError):
        pass
    try:  # Windows
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.ullTotalPhys / (1024 ** 3)
    except Exception:
        pass
    return None

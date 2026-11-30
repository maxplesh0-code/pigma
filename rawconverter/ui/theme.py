"""Light and dark palettes. Flat native-looking colours, no gradients."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette

from ..settings.settings import THEME_DARK, THEME_LIGHT, THEME_SYSTEM

#: A small amount of styling only: tighter tables and visible focus rings.
_COMMON_STYLE = """
QToolBar { border: 0px; padding: 2px; spacing: 3px; }
QTableView { gridline-color: palette(mid); }
QTableView::item { padding: 2px 4px; }
QHeaderView::section { padding: 4px 6px; border: 0px;
    border-right: 1px solid palette(mid); border-bottom: 1px solid palette(mid); }
QGroupBox { margin-top: 8px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 7px; padding: 0 3px; }
QPushButton { min-height: 22px; padding: 2px 10px; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QCheckBox:focus, QSlider:focus {
    outline: 1px solid palette(highlight);
}
QStatusBar::item { border: 0px; }
"""

_DARK = {
    QPalette.Window: "#202020",
    QPalette.WindowText: "#e8e8e8",
    QPalette.Base: "#161616",
    QPalette.AlternateBase: "#1e1e1e",
    QPalette.ToolTipBase: "#2b2b2b",
    QPalette.ToolTipText: "#e8e8e8",
    QPalette.Text: "#e8e8e8",
    QPalette.Button: "#2b2b2b",
    QPalette.ButtonText: "#e8e8e8",
    QPalette.BrightText: "#ff5555",
    QPalette.Link: "#4da3ff",
    QPalette.Highlight: "#2f6fb5",
    QPalette.HighlightedText: "#ffffff",
    QPalette.Mid: "#5c5c5c",
    QPalette.Dark: "#121212",
    QPalette.Shadow: "#000000",
    QPalette.PlaceholderText: "#9a9a9a",
}

_LIGHT = {
    QPalette.Window: "#f0f0f0",
    QPalette.WindowText: "#1a1a1a",
    QPalette.Base: "#ffffff",
    QPalette.AlternateBase: "#f6f6f6",
    QPalette.ToolTipBase: "#ffffe1",
    QPalette.ToolTipText: "#1a1a1a",
    QPalette.Text: "#1a1a1a",
    QPalette.Button: "#e9e9e9",
    QPalette.ButtonText: "#1a1a1a",
    QPalette.BrightText: "#c00000",
    QPalette.Link: "#0a53be",
    QPalette.Highlight: "#2f6fb5",
    QPalette.HighlightedText: "#ffffff",
    QPalette.Mid: "#c8c8c8",
    QPalette.Dark: "#a0a0a0",
    QPalette.Shadow: "#707070",
    QPalette.PlaceholderText: "#707070",
}

STATUS_COLOURS = {
    "light": {"Completed": "#1d6f2b", "Failed": "#b11b1b", "Processing": "#13457c",
              "Cancelled": "#7a5200", "Skipped": "#555555", "Waiting": None},
    "dark": {"Completed": "#6fcf84", "Failed": "#ff7b7b", "Processing": "#79b8ff",
             "Cancelled": "#e0b050", "Skipped": "#bbbbbb", "Waiting": None},
}


def _build(colours: dict) -> QPalette:
    palette = QPalette()
    for role, value in colours.items():
        colour = QColor(value)
        palette.setColor(QPalette.Active, role, colour)
        palette.setColor(QPalette.Inactive, role, colour)
    disabled = QColor(colours[QPalette.WindowText])
    disabled.setAlpha(110)
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, disabled)
    return palette


def resolved_theme(app, requested: str) -> str:
    """Turn ``system`` into light or dark using the platform colour scheme."""
    if requested in (THEME_LIGHT, THEME_DARK):
        return requested
    try:
        scheme = app.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return THEME_DARK
        if scheme == Qt.ColorScheme.Light:
            return THEME_LIGHT
    except Exception:
        pass
    window = app.palette().color(QPalette.Window)
    return THEME_DARK if window.lightness() < 128 else THEME_LIGHT


def apply_theme(app, requested: str = THEME_SYSTEM) -> str:
    """Apply a theme and return the one actually in use."""
    theme = resolved_theme(app, requested)
    try:
        app.setStyle("Fusion")
    except Exception:
        pass
    app.setPalette(_build(_DARK if theme == THEME_DARK else _LIGHT))
    app.setStyleSheet(_COMMON_STYLE)
    return theme


def status_colour(theme: str, status_text: str):
    value = STATUS_COLOURS.get(theme, STATUS_COLOURS["light"]).get(status_text)
    return QColor(value) if value else None

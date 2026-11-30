"""Application entry point."""
from __future__ import annotations

import logging
import os
import sys


USAGE = """RAW Image Converter

Usage:
  RAWImageConverter.exe [files or folders...]   open the window, importing these
  RAWImageConverter.exe --selftest             decode a RAW and write every format
  RAWImageConverter.exe --selftest-ui          build the window and close it again
  RAWImageConverter.exe --version              print the version
  RAWImageConverter.exe --help                 print this message
"""


def _selftest_ui() -> int:
    """Create the real window, let it settle, then close it. Used by the build."""
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        from .settings.settings import AppSettings
        from .ui.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        window = MainWindow(AppSettings())
        window.show()
        QTimer.singleShot(1200, app.quit)
        app.exec()
        title = window.windowTitle()
        rows = window.model.columnCount()
        window.loaders.shutdown()
        window.close()
    except Exception as exc:
        print(f"UI SELF TEST FAILED: {type(exc).__name__}: {exc}")
        return 1
    print(f"UI SELF TEST PASSED ({title}, {rows} columns)")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)

    from . import APP_NAME, APP_VERSION, ORG_NAME

    flags = {a.lower() for a in argv[1:] if a.startswith("-")}
    if flags & {"-h", "--help", "/?"}:
        print(USAGE)
        return 0
    if flags & {"-v", "--version"}:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0
    if "--selftest" in flags:
        from .selftest import run_selftest
        return run_selftest()
    if "--selftest-ui" in flags:
        return _selftest_ui()

    from .logging_setup import configure, install_excepthook

    logfile = configure()
    install_excepthook()
    log = logging.getLogger("rawconverter")
    log.info("Starting %s %s", APP_NAME, APP_VERSION)
    log.info("Log file: %s", logfile)

    from PySide6.QtWidgets import QApplication

    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(ORG_NAME)
    app.setDesktopFileName(APP_NAME)

    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "resources", "app.ico")
    if os.path.exists(icon_path):
        from PySide6.QtGui import QIcon
        app.setWindowIcon(QIcon(icon_path))

    from .settings.settings import AppSettings
    from .ui.main_window import MainWindow

    settings = AppSettings()
    window = MainWindow(settings)
    window.show()

    files = [a for a in argv[1:] if os.path.exists(a)]
    if files:
        window.import_paths(files)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

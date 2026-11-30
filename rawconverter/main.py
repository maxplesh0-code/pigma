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


def _ensure_console_output() -> None:
    """Write to the terminal that started a windowed build on Windows.

    The packaged executable is a GUI application, so it has no console of its
    own and ``sys.stdout`` is None. Attaching to the console of whoever
    launched it makes --version, --help and --selftest behave normally. An
    inherited pipe is left alone so redirection keeps working.
    """
    if sys.platform != "win32":
        return
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        import ctypes

        ATTACH_PARENT_PROCESS = -1
        if not ctypes.windll.kernel32.AttachConsole(ATTACH_PARENT_PROCESS):
            return
        for name in ("stdout", "stderr"):
            if getattr(sys, name, None) is None:
                setattr(sys, name, open("CONOUT$", "w", buffering=1,
                                        encoding="utf-8", errors="replace"))
        if getattr(sys, "stdin", None) is None:
            try:
                sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
            except OSError:
                pass
    except Exception:
        pass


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
    if flags:
        _ensure_console_output()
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

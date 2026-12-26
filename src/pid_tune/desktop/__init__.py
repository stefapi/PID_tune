"""Native desktop entry point. Qt is optional for command-line users."""

import argparse
import sys
from pathlib import Path


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from .window import Window

    parser = argparse.ArgumentParser(prog="PIDTune")
    parser.add_argument(
        "--cache", type=Path, default=Path.home() / ".cache" / "pid-tune-core"
    )
    parser.add_argument("files", type=Path, nargs="*")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName("PID Tune")
    app.setStyle("Fusion")
    window = Window(args.cache)
    window.show()
    if args.smoke_test:
        from PySide6.QtCore import QTimer

        if not args.files:
            return 2
        QTimer.singleShot(90000, lambda: window.cancel())

        def check():
            ok = window.report.get("status") == "completed" and window.tabs.isVisible()
            if ok:
                window.tabs.setCurrentWidget(window.explorer)
                plot = window.explorer.plot
                ok = plot.traces is not None and not plot.grab().isNull()
            app.exit(0 if ok else 1)

        window.loaded.connect(check)
    if args.files:
        window.load(args.files)
    return app.exec()

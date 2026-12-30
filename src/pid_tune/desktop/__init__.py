"""Native desktop entry point. Qt is optional for command-line users."""

import argparse
import sys
from pathlib import Path

from pid_tune import i18n


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from .language import LANGUAGES, configure

    parser = argparse.ArgumentParser(prog="PIDTune")
    parser.add_argument(
        "--cache", type=Path, default=Path.home() / ".cache" / "pid-tune-core"
    )
    parser.add_argument(
        "--lang", choices=tuple(LANGUAGES), help=" / ".join(LANGUAGES.values())
    )
    parser.add_argument("files", type=Path, nargs="*")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--acceptance-dir", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName("PID Tune")
    app.setStyle("Fusion")
    configure(app, args.cache, args.lang)
    from .window import Window

    window = Window(args.cache)
    window.show()
    if args.acceptance_dir:
        from .acceptance import exercise

        if len(args.files) != 1:
            parser.error(i18n.text("One test log required"))
        exercise(window, args.acceptance_dir)
    if args.smoke_test:
        from PySide6.QtCore import QTimer

        if not args.files:
            return 2
        window.open_guide()
        guide = window.guide
        if guide is None or guide.picker.count() != 4:
            return 1
        guide.reveal()
        from .guide import EXERCISES

        if (
            EXERCISES[guide.picker.currentIndex()].check
            not in guide.instructions.toPlainText()
        ):
            return 1
        guide.close()
        QTimer.singleShot(90000, lambda: window.cancel())

        expected: str | None = None

        def check():
            nonlocal expected
            ok = window.report.get("status") == "completed" and window.tabs.isVisible()
            if ok:
                window.tabs.setCurrentWidget(window.explorer)
                plot = window.explorer.plot
                ok = (
                    plot.traces is not None
                    and len(plot.traces.x) > 20
                    and not plot.grab().isNull()
                )
            if ok and expected is None:
                # Navigate the current log while a second import is outstanding.
                window.load(args.files)
                explorer = window.explorer
                explorer.view.setCurrentIndex(2)
                explorer.plot.pins = [2, 20]
                explorer.pin_range()
                expected = explorer.reference()
                return
            if not (
                ok
                and expected
                and window.explorer.reference() == expected
                and window.explorer.strip.selection == (2, 21)
            ):
                app.exit(1)
                return
            window.tabs.setCurrentWidget(window.pid)
            window.pid.analyze.click()
            if window.pid.worker is None:
                app.exit(1)

        def check_tracking():
            result = window.pid.result
            ok = bool(
                result
                and result.reference == expected
                and len(result.axes) == 3
                and all(axis.metrics or axis.blockers for axis in result.axes)
            )
            if (
                result
                and result.free_us
                and window.explorer.session["capabilities"]["setpoint_xyz"]
            ):
                from .maneuvers import ManeuverDialog
                from .response import ResponseDialog
                from .tracking import LABELS

                candidates = ManeuverDialog(window.pid, result, LABELS)
                ok = (
                    ok
                    and window.pid.gestures.isEnabled()
                    and not candidates.open_button.isEnabled()
                )
                candidates.deleteLater()

                diagnostic = ResponseDialog(window.pid, result)
                ok = (
                    ok
                    and i18n.text("Measured tracking") in diagnostic.direct.text()
                    and i18n.text("Insufficient duration") in diagnostic.coverage.text()
                    and not diagnostic.open_button.isEnabled()
                )
                diagnostic.deleteLater()
                ok = ok and all(
                    axis.metrics is not None
                    and len(axis.evidence) == 5
                    and axis.trace is not None
                    and len(axis.trace.time_ms) >= 2
                    and axis.contributions is not None
                    and len(axis.contributions.terms) == 4
                    and axis.response is not None
                    and axis.response.refusal == "few_windows"
                    for axis in result.axes
                )
            if not ok:
                app.exit(1)
                return
            window.tabs.setCurrentWidget(window.noise)
            window.noise.run_button.click()
            if window.noise.worker is None:
                app.exit(1)

        def check_noise():
            from ..advisor import inspect_session
            from .advisor import AdvisorDialog
            from .chain import ChainDialog
            from .trial import TrialDialog

            snapshot = inspect_session(window.cache, window.explorer.session)
            advisor = AdvisorDialog(window.diagnostics, snapshot)
            checked = (
                len(advisor.rows) == 22
                and not advisor.plan["all_clear"]
                and all(c["direction"] is None for c in advisor.rows)
                and not advisor.grab().isNull()
            )
            advisor.close()
            if not checked:
                app.exit(1)
                return
            panel = window.noise
            dialog = ChainDialog(panel, panel.ex.session)
            simulator = TrialDialog(
                dialog, panel.ex.session, dialog.result.stages[0], panel.ex
            )
            simulator.cutoff.setValue(350)
            ok = (
                not simulator.run_button.isEnabled()
                and i18n.text("Theory alone") in simulator.status.text()
                and len(simulator.plot.lines) == 2
                and simulator.test.variant.cutoff == 350
                and panel.result is None
                and i18n.text("No full window") in panel.summary.text()
                and not panel.jump.isEnabled()
                and not panel.regimes.isEnabled()
                and not panel.compare_button.isEnabled()
                and panel.chain_button.isEnabled()
                and len(dialog.result.stages) == 9
                and bool(dialog.plot.lines)
            )
            app.exit(0 if ok else 1)

        window.noise.finished.connect(check_noise)

        window.pid.finished.connect(check_tracking)
        window.loaded.connect(check)
    if args.files:
        window.load(args.files)
    return app.exec()

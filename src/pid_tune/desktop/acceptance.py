"""Noninteractive RC exercise on a disposable library, driven by check_release.py."""

import json
from pathlib import Path

from PySide6.QtWidgets import QApplication

from ..storage import annotations, checks, profiles
from .window import write_report


def exercise(window, directory: Path):
    """Use the same workers and exit path as the desktop. Never replace prior exports."""
    directory.mkdir(mode=0o700)
    panel = window.dashboard
    ex = window.explorer
    state: dict = {}

    def failed():
        QApplication.exit(1)

    def imported():
        if not ex.session or not panel.pending:
            failed()
            return
        panel.start()

    def analyzed():
        if "advisor" not in panel.results:
            failed()
            return
        session = ex.session
        advisor, _ = panel.results["advisor"]
        timeline, stops, _ = panel.results["events"]
        window.tabs.setCurrentWidget(ex)
        if not ex.plot.traces:
            failed()
            return
        (flight,) = profiles.live_flights(window.cache, [session])
        state.update(
            cached=session["cached"],
            frames=session["frames"],
            events=len(timeline.events),
            rebounds=stops["roll"].rebounds,
            first=advisor["plan"]["first"],
            cards=len(advisor["cards"]),
            directions=sum(
                row["proposal"] is not None
                for row in (
                    *advisor["plan"]["gains"]["rows"],
                    *advisor["plan"]["advanced"]["rows"],
                    *advisor["plan"]["filters"]["stages"],
                    *advisor["plan"]["filters"]["notches"],
                )
            ),
            profile=flight.uid,
            annotations=len(annotations.history(window.cache, session)),
            checks=[(r.uid, r.revision) for r in checks.records(window.cache)],
            views=sorted(filter(None, ex.views)),
            pins=list(ex.plot.pins),
        )
        write_report(directory / "report.json", window.report)
        ex.show_frames(0, 256)
        ex.start_export(
            ex.plot.traces, ex.plot.start, ex.plot.end, directory / "samples.csv"
        )

    def exported():
        if not (directory / "samples.csv").is_file() or not window.close():
            failed()
            return
        (directory / "result.json").write_text(json.dumps(state), encoding="utf-8")

    window.loaded.connect(imported)
    panel.finished.connect(analyzed)
    ex.exported.connect(exported)

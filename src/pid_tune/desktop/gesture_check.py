"""Read-only check of matched stops for calibration and repeated suggestions."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QVBoxLayout,
)

from pid_tune import i18n

from ..advisor.multivol import coverage
from ..analysis.witnesses import LIMITS
from .analysis_dialog import AnalysisDialog, Worker
from .before_after import HELP, METRICS
from .gesture_overlay import GestureOverlay
from .maneuvers import table
from .navigation import caption
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES, REASONS

CAUSES = {
    **REASONS,
    "no_partner": i18n.text("No stop available in front of this axis"),
    "mixed": i18n.text("Different criteria according to the comparative actions"),
    "window": i18n.text("Unusable response window"),
    "other_window": i18n.text("Corresponding unusable responses"),
    "taken": i18n.text("Correspondence already used"),
    "peak": (i18n.text("Peak deviation greater than {0} %").format(f"{LIMITS[0]:g}")),
    "duration": (
        i18n.text("Duration difference greater than {0} ms").format(f"{LIMITS[1]:g}")
    ),
    "gas": (
        i18n.text("Throttle deviation greater than {0} points").format(f"{LIMITS[2]:g}")
    ),
}


def decimal(value, digits=1):
    return "—" if value is None else (i18n.decimal(f"{value:.{digits}f}"))


class GestureCheck(AnalysisDialog):
    def __init__(self, parent, cache, sessions, axes, scope, *, minimum):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Check maneuvers"))
        self.resize(980, 760)
        self.minimum = minimum
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        layout.addWidget(
            caption(
                i18n.text("SETTINGS / PERSONAL CALIBRATION / MANEUVERS")
                if minimum is not None
                else i18n.text("Suggestions across flights"),
                "step",
            )
        )
        layout.addWidget(caption(scope, "cardTitle"))
        layout.addWidget(
            paragraph(
                "   →   ".join(
                    f"{s['file']} · {i18n.text('Session')} {s['index']}"
                    for s in sessions
                )
            )
        )
        self.message = paragraph(
            i18n.text("Searching for comparable stops and controlling motor margins...")
        )
        self.message.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.message)
        self.grid = table(
            [
                i18n.text("Axis"),
                i18n.text("Matches / Required"),
                i18n.text("Missing"),
                i18n.text("Measurement checks"),
            ]
            if minimum is not None
            else [
                i18n.text("Axis"),
                i18n.text("Matched"),
                *(name + unit for name, unit in METRICS),
            ]
        )
        if minimum is None:
            for column, help_text in enumerate(HELP, 2):
                self.grid.horizontalHeaderItem(column).setToolTip(help_text)
        self.grid.setAccessibleName(i18n.text("Maneuvers paired by axis"))
        header = self.grid.horizontalHeader()
        for i in range(3 if minimum is not None else 2):
            header.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self.grid.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.grid.verticalHeader().setMinimumSectionSize(44)
        if len(axes) > 1:
            self.grid.setMinimumHeight(190)
        layout.addWidget(self.grid, 1)
        controls = QHBoxLayout()
        self.title = caption(i18n.text("Details of stops"), "entryTitle")
        controls.addWidget(self.title)
        controls.addStretch()
        self.filter = QComboBox()
        self.filter.setEnabled(False)
        self.filter.setAccessibleName(i18n.text("Filter Stops"))
        self.filter.addItems(
            [
                i18n.text("All stops"),
                i18n.text("Not matched"),
                i18n.text("Matched"),
            ]
        )
        controls.addWidget(self.filter)
        layout.addLayout(controls)
        self.details = table(
            [
                i18n.text("Flight"),
                i18n.text("Time(s)"),
                i18n.text("Peak (°/s)"),
                i18n.text("Duration (ms)"),
                i18n.text("Throttle (%)"),
                i18n.text("Match or reason"),
            ]
        )
        self.details.setAccessibleName(
            i18n.text("Detail of stops on the selected axis")
        )
        for i in range(5):
            self.details.horizontalHeader().setSectionResizeMode(
                i, QHeaderView.ResizeMode.ResizeToContents
            )
        self.details.verticalHeader().setDefaultSectionSize(34)
        layout.addWidget(self.details, 2)
        self.hint = paragraph("")
        layout.addWidget(self.hint)
        self.grid.currentCellChanged.connect(self.draw)
        self.filter.currentIndexChanged.connect(self.draw)
        self.details.currentCellChanged.connect(self.explain)
        self.shown = []
        layout.addWidget(
            paragraph(
                i18n.text(
                    "This control does not store any files. The maneuvers are checked again when saving the pair."
                )
                if minimum is not None
                else i18n.text(
                    "Each stop is used once per comparison. These measurements do not validate the suggested setting."
                )
            )
        )
        actions = QHBoxLayout()
        actions.addStretch()
        self.overlay = QPushButton(i18n.text("Compare maneuvers"))
        self.overlay.setObjectName("primary")
        self.overlay.setEnabled(False)
        self.overlay.clicked.connect(self.show_overlay)
        self.details.cellDoubleClicked.connect(self.show_overlay)
        actions.addWidget(self.overlay)
        self.close_button = QPushButton(i18n.text("Cancel"))
        self.close_button.clicked.connect(self.reject)
        actions.addWidget(self.close_button)
        layout.addLayout(actions)
        self.worker = Worker(self, coverage, cache, sessions, axes, minimum)
        self.worker.finished.connect(self.finish)

    def finish(self):
        if not self.close_button.isEnabled():
            self.reject()
            return
        self.close_button.setText(
            i18n.text("Back to the tests")
            if self.minimum is not None
            else i18n.text("Close")
        )
        rows = self.worker.result
        if not rows:
            self.message.setText(self.worker.error or i18n.text("Check stopped."))
            return
        self.filter.setEnabled(True)
        if self.minimum is None:
            self.display_medians(rows)
            return
        fill(
            self.grid,
            [
                [
                    AXIS_NAMES[r.axis],
                    f"{r.count if r.count is not None else '—'} / {self.minimum}",
                    str(max(0, self.minimum - r.count)) if r.count is not None else "—",
                    r.issue or i18n.text("Comprehensive measures"),
                ]
                for r in rows
            ],
        )
        for i, r in enumerate(rows):
            self.grid.item(i, 3).setForeground(
                QColor("#ffc067" if r.issue else "#71dcbe")
            )
        self.grid.setCurrentCell(0, 0)
        if any(r.issue for r in rows):
            text = i18n.text(
                "Incomplete pair. Check the logged channels and search for stops at comparable speeds and throttle levels."
            )
        else:
            text = i18n.text(
                "The required actions and measurements are available. Check the flight conditions before recording the pair."
            )
        self.message.setText(text)

    def display_medians(self, rows):
        lines = []
        for row in rows:
            cells = [
                f"{decimal(a, 2)} → {decimal(b, 2)}"
                if a is not None and b is not None
                else "—"
                for a, b in row.medians
            ]
            lines.append(
                [
                    AXIS_NAMES[row.axis],
                    str(row.count) if row.count is not None else "—",
                    *(cells or ["—"] * len(METRICS)),
                ]
            )
        fill(self.grid, lines)
        self.grid.setCurrentCell(0, 0)

    def draw(self, *_):
        i = self.grid.currentRow()
        if not self.worker.result or i < 0:
            return
        row = self.worker.result[i]
        if self.minimum is None:
            self.message.setText(
                row.issue
                or i18n.text(
                    "Medians for matched stops only. Active flight → selected flight. A dash indicates missing data."
                )
            )
        mode = self.filter.currentIndex()
        self.shown = [
            d for d in row.details if not mode or (mode == 1) == bool(d.reasons)
        ]
        self.title.setText(
            i18n.text("{0} · Stops displayed {1} / {2}").format(
                f"{AXIS_NAMES[row.axis]}", f"{len(self.shown)}", f"{len(row.details)}"
            )
        )
        rows = []
        for d in self.shown:
            text = " · ".join(
                CAUSES.get(k, i18n.text("Incomplete setpoints")) for k in d.reasons
            )
            if d.partner is not None:
                text = i18n.text("Matched to flight {0} at {1} s").format(
                    f"{2 - d.side}", f"{decimal(d.partner, 3)}"
                )
            rows.append(
                [
                    str(d.side + 1),
                    decimal(d.seconds, 3),
                    decimal(d.peak),
                    decimal(d.duration),
                    decimal(d.gas),
                    text,
                ]
            )
        self.details.setCurrentCell(-1, -1)
        fill(self.details, rows)
        for j, d in enumerate(self.shown):
            self.details.item(j, 5).setForeground(
                QColor("#ffc067" if d.reasons else "#71dcbe")
            )
        self.details.scrollToTop()
        if rows:
            self.details.setCurrentCell(0, 0)
        else:
            self.hint.setText(i18n.text("No stops to display for this selection."))

    def show_overlay(self, *_):
        if not self.overlay.isEnabled():
            return
        row = self.worker.result[self.grid.currentRow()]
        dialog = GestureOverlay(self, row, self.shown[self.details.currentRow()])
        dialog.exec()
        dialog.deleteLater()

    def explain(self, index, *_):
        self.overlay.setEnabled(
            0 <= index < len(self.shown) and self.shown[index].stop is not None
        )
        if not 0 <= index < len(self.shown):
            return
        d = self.shown[index]
        reasons = set(d.reasons)
        if not reasons:
            hint = i18n.text(
                "A pair appears twice, once per flight. The sign of the peak indicates the direction of the setpoint."
            )
        elif reasons & {"excluded", "pair_excluded"}:
            hint = i18n.text(
                "Check local exclusions. Dismissed maneuvers are not reused."
            )
        elif reasons & {"window", "other_window"}:
            hint = i18n.text(
                "Check the log continuity and search for stops without counter-command during the next 150 ms."
            )
        elif "taken" in reasons:
            hint = i18n.text(
                "Each stop only serves once. Look for more similar maneuvers in the other flight."
            )
        elif "no_partner" in reasons:
            hint = i18n.text(
                "Search the other log for free Acro stops on the same axis."
            )
        elif any(k.startswith("missing_") or k == "unknown_gas" for k in reasons):
            hint = i18n.text("Check for setpoint and throttle in both logs.")
        else:
            hint = i18n.text(
                "Compare maneuvers of the same direction and throttle speed. Maximum deviations · peak {0} %, duration {1} ms, throttle {2} points."
            ).format(f"{LIMITS[0]:g}", f"{LIMITS[1]:g}", f"{LIMITS[2]:g}")
        self.hint.setText(hint)

"""Inspect a mode-specific peak without changing the flight selection."""

from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from pid_tune import i18n

from ..analysis.health import AXIS
from ..analysis.navigation import Selection
from ..blackbox.settings import AXES
from .maneuvers import number, table
from .response import label
from .stop_response import fill


def score(stats):
    rms = i18n.decimal(number(stats["rms_dps"], 2))
    ratio = i18n.decimal(number(stats["relative_pct"], 1))
    return f"{rms} °/s · {ratio} %" if stats["frames"] else "—"


class PeakDialog(QDialog):
    def __init__(self, parent, session):
        super().__init__(parent)
        self.resize(960, 440)
        self.setWindowTitle(i18n.text("Tracking by mode"))
        layout = QVBoxLayout(self)
        heading = label()
        heading.setText(
            f"{session['file']} · {i18n.text('Session')} {session['index']}"
        )
        layout.addWidget(heading)
        note = label()
        note.setText(
            i18n.text(
                "RMS error in °/s and as a percentage of RMS setpoint. The second score omits up to 150 ms on each side of the largest error. Advice still uses the full data."
            )
        )
        layout.addWidget(note)
        self.grid = table(
            [
                i18n.text("Mode"),
                i18n.text("Axis"),
                i18n.text("Full sample"),
                i18n.text("Outside peak"),
                i18n.text("Frames"),
                i18n.text("Peak") + " (s)",
                i18n.text("Peak") + " (°/s)",
            ]
        )
        layout.addWidget(self.grid)
        self.targets = []
        rows = []
        for mode, axes in session["tracking_sensitivity"].items():
            for axis, item in axes.items():
                peak = item["peak"]
                full, outside = item["full"], item["outside_peak"]
                self.targets.append((AXES.index(axis), peak))
                rows.append(
                    [
                        "Acro" if mode == "acro" else "ANGLE",
                        AXIS[axis],
                        score(full),
                        score(outside),
                        f"{full['frames']} → {outside['frames']}",
                        i18n.decimal(number(peak["relative_s"], 3)),
                        i18n.decimal(number(peak["absolute_dps"])),
                    ]
                )
        fill(self.grid, rows)
        self.grid.resizeColumnsToContents()
        self.detail = label()
        layout.addWidget(self.detail)
        self.grid.currentCellChanged.connect(self.describe)
        self.grid.setCurrentCell(0, 0)
        self.grid.itemDoubleClicked.connect(self.accept)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        buttons.addStretch()
        close = QPushButton(i18n.text("Close"))
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        self.open_peak = QPushButton(i18n.text("Show peak in curves"))
        self.open_peak.clicked.connect(self.accept)
        self.open_peak.setDefault(True)
        buttons.addWidget(self.open_peak)

    def describe(self, row, *_):
        peak = self.targets[row][1]
        hits = peak["motor_limit_frames"]
        self.detail.setText(
            i18n.text(
                "Frames at the motor ceiling in the peak window: {0} / {1}. This alone does not establish the cause."
            ).format("—" if hits is None else hits, peak["stop"] - peak["first"])
        )

    def locate(self, host, session):
        if host.explorer.session is not session:
            return
        host.tabs.setCurrentWidget(host.explorer)
        data = host.explorer.plot.traces
        if data is None:
            return
        i, peak = self.targets[self.grid.currentRow()]
        signals = (
            f"setpoint[{i}]",
            f"gyroADC[{i}]",
            f"error[{i}]",
            "setpoint[3]",
            "motorMargin",
        )
        ref = Selection(
            int(data.x[peak["first"]]),
            int(data.x[peak["stop"] - 1]) + 1,
            (peak["frame"],),
            i,
            i18n.text("Peak"),
            signals,
        )
        host.explorer.restore(ref.encode(data))

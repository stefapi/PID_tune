"""Same-session comparison with explicit masks and independent visual traces."""

import numpy as np
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..analysis.confrontation import compare
from .bode import LogPlot
from .comparison import conditions
from .maneuvers import number, table
from .response import label
from .series import COLORS, Series

BLOCKERS = {
    "feedforward": i18n.text("Active feedforward · different routes, masked gap"),
    "unknown_f": i18n.text("Feedforward not verified · masked deviation"),
    "disjoint": i18n.text("No common frequency"),
    "repetitions": i18n.text(
        "Select the repeatable reference to measure the deviation"
    ),
}


def context(items):
    def avg(key):
        vals = [getattr(c, key) for c in items]
        return number(np.mean(vals), 1) if vals and None not in vals else "—"

    return i18n.text("{0} % · {1} rpm · raw battery {2}").format(
        f"{avg('throttle')}", f"{avg('rpm')}", f"{avg('battery_raw')}"
    )


class Overlay(QWidget):
    def __init__(self, analysis, reasons):
        super().__init__()
        self.reasons = reasons
        self.result = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.selection = QComboBox()
        self.selection.addItems(
            [
                i18n.text("Free Acro"),
                i18n.text("Moderate acro"),
            ]
        )
        self.selection.setToolTip(
            i18n.text(
                "Moderate · throttle strictly between 12 and 45%, setpoint < 400 °/s in absolute value, standard axis deviation > 6 °/s"
            )
        )
        row.addWidget(self.selection)
        self.mode = QComboBox()
        self.mode.addItems(
            [
                i18n.text("Overlay", context="confrontation"),
                i18n.text("Frequency Detail"),
            ]
        )
        row.addWidget(self.mode)
        self.summary = label()
        self.summary.setToolTip(
            i18n.text(
                "5–100 Hz · Vertical lines mark shared bins. Δ = H Acro / H CHIRP − 1. Frequencies below 5 Hz remain visible to help locate the plateau."
            )
        )
        row.addWidget(self.summary, 1)
        self.stack = QStackedWidget()
        self.plot = LogPlot()
        self.grid = table(["Hz", "CHIRP", "Acro", "Re(Δ)", "Im(Δ)", "|Δ| %"])
        self.stack.addWidget(self.plot)
        self.stack.addWidget(self.grid)
        self.mode.currentIndexChanged.connect(self.stack.setCurrentIndex)
        layout.addWidget(self.stack, 1)
        self.info = label()
        layout.addWidget(self.info)
        scope = label()
        scope.setText(
            "Acro · "
            + (
                conditions(analysis)
                if analysis
                else i18n.text("full session without filter")
            )
            + i18n.text(" · Non-verifiable changes in profile")
        )
        layout.addWidget(scope)

    def display(self, axis, curve, selected, options, contexts):
        self.result = None
        self.info.clear()
        self.grid.setRowCount(0)
        free = options.get(
            (axis, "moderate" if self.selection.currentIndex() else "all")
        )
        if not free or not curve:
            msg = (
                i18n.text("Acro not available")
                if not free
                else i18n.text("Reference CHIRP not available")
            )
            self.summary.setText(msg)
            self.plot.display([], (), "", msg)
            return
        passages = [contexts[q.first] for q in selected]
        r = compare(curve, free, passages)
        self.result = r
        verdict = (
            BLOCKERS[r.blocker]
            if r.blocker
            else (i18n.text("Median {0} %").format(f"{r.median_pct:.2f}"))
        )
        if r.common.sum() == 1 and not r.blocker:
            verdict = i18n.text("Isolated point {0} %").format(f"{r.median_pct:.2f}")
        self.summary.setText(
            i18n.text("{0}/{1} common · {2}").format(
                f"{r.common.sum()}", f"{len(r.frequency)}", f"{verdict}"
            )
        )
        self.info.setText(
            i18n.text(
                "CHIRP (Turquoise) · {0}\nAcro (orange) · {1} · {2} windows · weight F {3} · peak {4}"
            ).format(
                f"{context(passages)}",
                f"{context([free.conditions])}",
                f"{free.windows}",
                f"{number(free.weight, 0)}",
                f"{number(free.conditions.f_peak, 0)}",
            )
        )
        lines = []
        for c, color in zip((curve, free.curve), COLORS[:2], strict=True):
            sl = (c.frequency > 0) & (c.frequency <= 100)
            valid = np.isfinite(c.transfer)
            rows = (c.gain_db, c.phase_deg, np.where(valid, c.coherence, np.nan))
            if (valid & sl).any():
                lines.append(
                    Series(np.log10(c.frequency[sl]), tuple(a[sl] for a in rows), color)
                )
        self.plot.common = np.log10(r.frequency[r.common])
        self.plot.display(
            lines,
            (
                i18n.text("Gain dB"),
                i18n.text("Phase °"),
                i18n.text("Coherence"),
            ),
            "Hz",
            i18n.text("No qualified frequency"),
        )
        self.grid.setRowCount(len(r.frequency))
        for i, f in enumerate(r.frequency):
            delta = r.delta[i]
            fields = (
                number(f, 2),
                self.reasons[r.reference_reason[i]],
                self.reasons[r.free_reason[i]],
                number(delta.real, 4),
                number(delta.imag, 4),
                number(100 * abs(delta), 2),
            )
            for j, text in enumerate(fields):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                self.grid.setItem(i, j, cell)

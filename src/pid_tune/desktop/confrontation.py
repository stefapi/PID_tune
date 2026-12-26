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

from ..analysis.confrontation import compare
from .bode import LogPlot
from .comparison import conditions
from .maneuvers import number, table
from .response import label
from .series import COLORS, Series

BLOCKERS = {
    "feedforward": "Feedforward actif · voies différentes, écart masqué",
    "unknown_f": "Feedforward non vérifié · écart masqué",
    "disjoint": "Aucune fréquence commune",
    "repetitions": "Choisir la référence répétable pour mesurer l’écart",
}


def context(items):
    def avg(key):
        vals = [getattr(c, key) for c in items]
        return number(np.mean(vals), 1) if vals and None not in vals else "—"

    return f"{avg('throttle')} % · {avg('rpm')} tr/min · batterie brute {avg('battery_raw')}"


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
        self.selection.addItems(["Acro libre", "Acro modéré"])
        self.selection.setToolTip(
            "Modéré · gaz strictement entre 12 et 45 %, consignes < 400 °/s en valeur absolue, écart type de l’axe > 6 °/s"
        )
        row.addWidget(self.selection)
        self.mode = QComboBox()
        self.mode.addItems(["Superposition", "Détail par fréquence"])
        row.addWidget(self.mode)
        self.summary = label()
        self.summary.setToolTip(
            "5–100 Hz · les traits verticaux marquent les raies communes. Δ = H Acro / H CHIRP − 1. Les valeurs sous 5 Hz restent visibles pour situer le plateau."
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
            + (conditions(analysis) if analysis else "session entière sans filtre")
            + " · changements de profil non vérifiables"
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
            msg = "Acro indisponible" if not free else "Référence CHIRP indisponible"
            self.summary.setText(msg)
            self.plot.display([], (), "", msg)
            return
        passages = [contexts[q.first] for q in selected]
        r = compare(curve, free, passages)
        self.result = r
        verdict = (
            BLOCKERS[r.blocker] if r.blocker else f"Médiane |Δ| {r.median_pct:.2f} %"
        )
        if r.common.sum() == 1 and not r.blocker:
            verdict = f"Point isolé · |Δ| {r.median_pct:.2f} %"
        self.summary.setText(
            f"{r.common.sum()}/{len(r.frequency)} communes · {verdict}"
        )
        self.info.setText(
            f"CHIRP (turquoise) · {context(passages)}\nAcro (orange) · {context([free.conditions])} · {free.windows} fenêtres · poids F {number(free.weight, 0)} · pic |F| {number(free.conditions.f_peak, 0)}"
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
            ("Gain dB", "Phase °", "Cohérence"),
            "Hz",
            "Aucune fréquence qualifiée",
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

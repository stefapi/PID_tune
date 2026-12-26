"""Inspect a frozen spectrum and its experimental step reconstruction."""

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..analysis.response import MIN_BAND_HZ, MIN_WINDOWS, Response
from ..analysis.tracking import Tracking

REASONS = {
    "few_windows": f"Durée insuffisante · minimum {MIN_WINDOWS} fenêtres",
    "weak_input": "Excitation insuffisante",
    "low_coherence": "Cohérence inférieure à 0,80",
    "unstable": "Moins de trois blocs concordants",
    "dc": "Gain continu non confirmé",
    "bandwidth": f"Bande continue insuffisante pour la montée et le pic (minimum {MIN_BAND_HZ} Hz)",
    "dispersion": "Réponse trop variable entre blocs",
    "plateau": "Plateau indéterminé",
    "regularization": "Estimation trop sensible à la régularisation",
    "threshold": "Seuil de montée non observé",
}


class Curves(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(190)
        self.response: Response | None = None
        self.step = False

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#121d30"))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.response
        if r is not None:
            s = r.spectrum
            if self.step and r.curve is not None and r.blocks is not None:
                t = np.arange(len(r.curve)) * 1000 / s.rate
                self.series(painter, t, [("Réponse", r.curve)], "ms", r.blocks)
            elif not self.step and s.accepted.any():
                end = min(len(s.frequency), int(np.flatnonzero(s.accepted)[-1]) + 2)
                self.series(
                    painter,
                    s.frequency[:end],
                    [
                        ("Gain", abs(s.transfer[:end])),
                        ("Phase °", np.angle(s.transfer[:end], deg=True)),
                        ("Cohérence", s.coherence[:end]),
                    ],
                    "Hz",
                )
            else:
                painter.setPen(QColor("#c1cee1"))
                message = REASONS.get(r.refusal, "Aucune fréquence exploitable")
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, message)
        painter.end()

    def series(self, p, x, rows, unit, blocks=None):
        left = 95
        w = self.width() - left - 48
        h = (self.height() - 28) / len(rows)
        px = left + x * w / x[-1]
        for j in range(6):
            pos = int(left + j * w / 5)
            p.setPen(QColor("#2a3952"))
            p.drawLine(pos, 0, pos, self.height() - 26)
            p.setPen(QColor("#b8c5d9"))
            p.drawText(pos - 30, self.height() - 7, f"{x[-1] * j / 5:.3g} {unit}")
        for i, (name, y) in enumerate(rows):
            top = i * h
            values = y if blocks is None else np.vstack([y, blocks])
            lo, hi = float(np.nanmin(values)), float(np.nanmax(values))
            if name == "Cohérence":
                lo, hi = 0, 1
            elif name == "Gain":
                lo, hi = min(lo, 0.95), max(hi, 1.05)
            elif name == "Phase °":
                lo, hi = min(lo, -5), max(hi, 5)
            elif hi - lo < 1e-4:
                hi += 0.01
                lo -= 0.01
            p.setPen(QColor("#b8c5d9"))
            p.drawText(6, int(top + 15), f"{hi:.4g}")
            p.drawText(6, int(top + h / 2 + 5), name)
            p.drawText(6, int(top + h - 4), f"{lo:.4g}")

            def screen(a, top=top, hi=hi, lo=lo):
                return top + 7 + (hi - a) * (h - 14) / (hi - lo)

            if blocks is not None:
                high = screen(blocks.max(axis=0))
                low = screen(blocks.min(axis=0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(132, 115, 243, 120))
                p.drawPolygon(
                    QPolygonF(
                        [QPointF(a, b) for a, b in zip(px, high, strict=True)]
                        + [
                            QPointF(a, b)
                            for a, b in zip(px[::-1], low[::-1], strict=True)
                        ]
                    )
                )
            py = screen(y)
            p.setPen(QPen(QColor("#5de0cb"), 1.8))
            edges = np.flatnonzero(np.diff(np.isfinite(y), prepend=False, append=False))
            for a, b in edges.reshape(-1, 2):
                # Wrapped phase is discontinuous at ±180 degrees.
                jumps = (
                    np.flatnonzero(abs(np.diff(y[a:b])) > 180) + a + 1
                    if name == "Phase °"
                    else []
                )
                for stop in [*jumps, b]:
                    points = QPolygonF([QPointF(px[k], py[k]) for k in range(a, stop)])
                    if stop - a > 1:
                        p.drawPolyline(points)
                    if stop - a < 30:
                        for point in points:
                            p.drawEllipse(point, 2.5, 2.5)
                    a = stop


def label():
    text = QLabel()
    text.setWordWrap(True)
    text.setTextFormat(Qt.TextFormat.PlainText)
    return text


class ResponseDialog(QDialog):
    def __init__(self, parent, result: Tracking):
        super().__init__(parent)
        self.setWindowTitle("Suivi en Acro libre · Welch et Wiener")
        self.resize(880, 620)
        self.analysis = result
        self.target: tuple[int, int, int] | None = None
        layout = QVBoxLayout(self)
        self.axis = QComboBox()
        self.axis.addItems(["Roulis", "Tangage", "Lacet"])
        layout.addWidget(self.axis)
        self.summary = label()
        self.summary.setToolTip(
            "Qualification par fréquence · cohérence ≥ 0,80 et au moins 3 blocs sur 4 avec cohérence ≥ 0,70 et écart complexe ≤ 15 %."
        )
        layout.addWidget(self.summary)
        self.tabs = QTabWidget()
        self.transfer = Curves()
        self.step = Curves()
        self.step.step = True
        self.tabs.addTab(self.transfer, "Transfert de Welch")
        self.tabs.addTab(self.step, "Échelon reconstruit")
        self.table = QTableWidget(0, 7)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setHorizontalHeaderLabels(
            [
                "Hz",
                "PSD entrée",
                "Gain",
                "Phase °",
                "Cohérence",
                "Blocs",
                "Qualification",
            ]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabs.addTab(self.table, "Fréquences")
        layout.addWidget(self.tabs)
        self.info = label()
        layout.addWidget(self.info)
        row = QHBoxLayout()
        self.windows = QComboBox()
        row.addWidget(self.windows, 1)
        self.open_button = QPushButton("Ouvrir la fenêtre dans Courbes")
        self.open_button.clicked.connect(self.open_window)
        row.addWidget(self.open_button)
        layout.addLayout(row)
        self.axis.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def open_window(self):
        r = self.analysis.axes[self.axis.currentIndex()].response
        i = self.windows.currentIndex()
        if r and i >= 0:
            start = int(r.spectrum.starts[i])
            self.target = (self.axis.currentIndex(), start, start + r.spectrum.size)
            self.accept()

    def refresh(self):
        axis = self.analysis.axes[self.axis.currentIndex()]
        r = axis.response
        self.windows.clear()
        self.table.setRowCount(0)
        self.open_button.setEnabled(bool(r and len(r.spectrum.starts)))
        self.transfer.response = self.step.response = r
        self.transfer.update()
        self.step.update()
        if not r:
            self.summary.setText("Suivi ou cadence indisponible pour cet axe.")
            self.info.setText("")
            return
        s = r.spectrum
        self.summary.setText(
            f"{s.rate:.2f} Hz · Hann {s.size} trames ({1000 * s.size / s.rate:.1f} ms) · 50 % de recouvrement · Δf {s.rate / s.size:.3f} Hz\n"
            f"{len(s.starts)} fenêtres · {s.rejected_clock} rejetées pour dérive temporelle · {s.accepted.sum()} / {len(s.frequency)} fréquences retenues · PSD en (°/s)²/Hz"
        )
        self.windows.addItems(
            [
                f"Fenêtre {i + 1} · trames {a} à {a + s.size - 1}"
                for i, a in enumerate(s.starts)
            ]
        )
        self.table.setRowCount(len(s.frequency))
        for i, f in enumerate(s.frequency):
            vals = [
                f"{f:.3f}",
                f"{s.input_psd[i]:.4g}",
                "—",
                "—",
                "—",
                f"{s.votes[i]}/4",
                REASONS.get(s.reasons[i], "Retenue"),
            ]
            if s.accepted[i]:
                vals[2:5] = [
                    f"{abs(s.transfer[i]):.4g}",
                    f"{np.angle(s.transfer[i], deg=True):+.2f}",
                    f"{s.coherence[i]:.3f}",
                ]
            for j, text in enumerate(vals):
                self.table.setItem(i, j, QTableWidgetItem(text))
        if r.step and r.curve is not None and r.blocks is not None:
            m = r.step
            settling = (
                f"{m.settling_ms:.2f} ms"
                if m.settling_ms is not None
                else "non observée"
            )
            spread = float(np.ptp(r.blocks, axis=0).max())
            self.info.setText(
                f"Wiener · reconstruction expérimentale sur {1000 * (len(r.curve) - 1) / s.rate:.1f} ms · plateau {m.plateau:.3f} · montée 10–90 % {m.rise_ms:.2f} ms · dépassement {m.overshoot_pct:.2f} % · stabilisation ±2 % {settling}\nEnveloppe min–max de 4 blocs temporels · écart maximal {spread:.3f} pour un échelon unitaire"
            )
        else:
            self.info.setText(
                "Wiener · reconstruction indisponible · " + REASONS[r.refusal]
            )

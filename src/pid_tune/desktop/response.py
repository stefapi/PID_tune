"""Inspect a frozen spectrum and its experimental step reconstruction."""

import numpy as np
from PySide6.QtCore import Qt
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
)

from ..analysis.response import MIN_BAND_HZ, MIN_WINDOWS, Response
from ..analysis.tracking import Tracking
from .series import COLORS, Curves, Series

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


def plot_responses(transfer: Curves, step: Curves, responses: list[Response | None]):
    spectra, steps = [], []
    for color, r in zip(COLORS, responses):
        if not r:
            continue
        s = r.spectrum
        if s.accepted.any():
            end = min(len(s.frequency), int(np.flatnonzero(s.accepted)[-1]) + 2)
            spectra.append(
                Series(
                    s.frequency[:end],
                    (
                        abs(s.transfer[:end]),
                        np.angle(s.transfer[:end], deg=True),
                        s.coherence[:end],
                    ),
                    color,
                )
            )
        if r.step and r.curve is not None and r.blocks is not None:
            steps.append(
                Series(
                    np.arange(len(r.curve)) * 1000 / s.rate, (r.curve,), color, r.blocks
                )
            )
    message = "Consulter les motifs de refus ci-dessous."
    if len(responses) == 1:
        single = responses[0]
        message = (
            REASONS.get(single.refusal, "Aucune fréquence exploitable")
            if single
            else "Suivi ou cadence indisponible"
        )
    transfer.display(spectra, ("Gain", "Phase °", "Cohérence"), "Hz", message)
    step.display(steps, ("Réponse",), "ms", message)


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
        plot_responses(self.transfer, self.step, [r])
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

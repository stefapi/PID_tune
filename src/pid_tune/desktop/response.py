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
    QTableWidgetSelectionRange,
    QTabWidget,
    QVBoxLayout,
)

from ..analysis.bode import free_bode
from ..analysis.response import MIN_BAND_HZ, MIN_WINDOWS, Response, Spectrum
from ..analysis.tracking import Tracking
from .bode import BodeView
from .series import COLORS, Curves, Series

BLOCKERS = {
    "invalid_clock": "Horloge ou cadence invalide",
    "missing_throttle": "Gaz du mélangeur indisponibles",
    "too_short": "Deux trames au minimum sont nécessaires",
    "no_free_interval": "Aucun intervalle continu en Acro libre",
    "filtered": "Aucune paire de trames ne satisfait les filtres",
    "missing_samples": "Aucune paire de mesures valides",
    "missing": "Champ absent",
    "unknown_scale": "Unité non qualifiée",
}


def reason(code: str) -> str:
    key, _, name = code.partition(":")
    return " ".join((BLOCKERS.get(key, key), name)).strip()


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


def coverage(s: Spectrum) -> str:
    count = int(s.accepted.sum())
    if not count:
        return (
            "Welch · aucune fréquence qualifiée · premier rejet à 0 Hz · "
            + REASONS[s.reasons[0]]
        )
    gap = s.first_gap
    if gap is None:
        return (
            f"Welch · toutes les fréquences qualifiées jusqu’à {s.frequency[-1]:.2f} Hz"
        )
    if gap == 0:
        edge = "composante continue rejetée"
    elif gap == 1:
        edge = "seul le continu précède le premier trou"
    else:
        edge = f"bande continue de 0 à {s.continuous_hz:.2f} Hz"
    return f"Welch partiel · {edge} · premier rejet à {s.frequency[gap]:.2f} Hz · {REASONS[s.reasons[gap]]}"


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
    missing = "Aucun transfert qualifié"
    if len(responses) == 1 and responses[0]:
        missing = coverage(responses[0].spectrum)
    transfer.display(spectra, ("Gain", "Phase °", "Cohérence"), "Hz", missing)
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
        self.resize(965, 685)
        self.analysis = result
        self.target: tuple[int, int, int] | None = None
        layout = QVBoxLayout(self)
        self.axis = QComboBox()
        self.axis.addItems(["Roulis", "Tangage", "Lacet"])
        header = QHBoxLayout()
        header.addWidget(self.axis)
        self.direct = label()
        self.direct.setObjectName("eyebrow")
        header.addWidget(self.direct, 1)
        layout.addLayout(header)
        self.summary = label()
        self.summary.setToolTip(
            "Qualification par fréquence · cohérence ≥ 0,80 et au moins 3 blocs sur 4 avec cohérence ≥ 0,70 et écart complexe ≤ 15 %."
        )
        layout.addWidget(self.summary)
        self.coverage = label()
        layout.addWidget(self.coverage)
        self.regions = QComboBox()
        self.regions.setAccessibleName("Bandes, raies isolées et motifs de rejet")
        row = QHBoxLayout()
        row.addWidget(self.regions, 1)
        self.inspect = QPushButton("Voir les fréquences")
        self.inspect.clicked.connect(self.inspect_region)
        row.addWidget(self.inspect)
        layout.addLayout(row)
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
                "Cohérence brute",
                "Blocs",
                "Qualification",
            ]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header_item = self.table.horizontalHeaderItem(4)
        assert header_item is not None
        header_item.setToolTip(
            "Cohérence brute avant qualification. Non définie si un canal est nul ou avec moins de deux fenêtres."
        )
        self.tabs.addTab(self.table, "Fréquences")
        self.bode = BodeView()
        self.tabs.addTab(self.bode, "Bode · vol libre")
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

    def inspect_region(self):
        region = self.regions.currentData()
        if region is not None:
            self.tabs.setCurrentWidget(self.table)
            self.table.clearSelection()
            self.table.setCurrentCell(region.start, 0)
            self.table.setRangeSelected(
                QTableWidgetSelectionRange(
                    region.start, 0, region.stop - 1, self.table.columnCount() - 1
                ),
                True,
            )
            self.table.scrollToItem(
                self.table.item(region.start, 0),
                QAbstractItemView.ScrollHint.PositionAtTop,
            )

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
        self.regions.clear()
        self.coverage.clear()
        self.inspect.setEnabled(bool(r))
        self.regions.setEnabled(bool(r))
        m = axis.metrics
        blockers = " · ".join(map(reason, axis.blockers))
        self.direct.setText(
            f"Suivi mesuré · {m.duration_us / 1e6:.3f} s · erreur RMS {m.rms:.2f} °/s · pic signé {m.peak_error:+.2f} °/s"
            if m
            else "Suivi indisponible · " + blockers
        )
        self.table.setRowCount(0)
        self.open_button.setEnabled(bool(r and len(r.spectrum.starts)))
        plot_responses(self.transfer, self.step, [r])
        self.bode.display(free_bode(r.spectrum) if r else None)
        if not r:
            self.summary.setText(
                "Welch et Wiener indisponibles · " + (blockers or "cadence inconnue")
            )
            self.info.setText("")
            return
        s = r.spectrum
        self.coverage.setText(coverage(s))
        for region in s.regions:
            start, end = s.frequency[region.start], s.frequency[region.stop - 1]
            span = (
                f"{start:.3f}–{end:.3f} Hz" if end > start else f"Raie à {start:.3f} Hz"
            )
            status = REASONS[region.reason] if region.reason else "Retenue"
            self.regions.addItem(f"{span} · {status}", region)
        self.summary.setText(
            f"{s.rate:.2f} Hz · Hann {s.size} trames ({1000 * s.size / s.rate:.1f} ms) · 50 % de recouvrement · Δf {s.rate / s.size:.3f} Hz\n"
            f"{len(s.starts)} fenêtres · {s.covered_seconds:.3f} s sans double comptage · {s.rejected_clock} rejets d’horloge · {s.accepted.sum()} / {len(s.frequency)} fréquences retenues · PSD en (°/s)²/Hz"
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
                f"{s.input_psd[i]:.4g}" if len(s.starts) else "—",
                "—",
                "—",
                f"{s.raw_coherence[i]:.4f}" if np.isfinite(s.raw_coherence[i]) else "—",
                f"{s.votes[i]}/4" if len(s.starts) else "—",
                REASONS.get(s.reasons[i], "Retenue"),
            ]
            if s.accepted[i]:
                vals[2:4] = [
                    f"{abs(s.transfer[i]):.4g}",
                    f"{np.angle(s.transfer[i], deg=True):+.2f}",
                ]
            for j, text in enumerate(vals):
                item = QTableWidgetItem(text)
                if j == 4 and not s.accepted[i]:
                    item.setToolTip("Valeur brute · fréquence exclue du transfert")
                self.table.setItem(i, j, item)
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

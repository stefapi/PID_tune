"""Inspect a full session independently of the current Acro selection."""

import numpy as np
from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
)

from ..analysis.chirp import analyze_session, combine
from ..analysis.confrontation import prepare
from ..blackbox.settings import AXES
from .bode import BodeView
from .confrontation import Overlay
from .maneuvers import number, table
from .response import REASONS, label

REJECTIONS = {
    "firmware": "Révision non vérifiée",
    "debug": "Debug CHIRP absent",
    "phase": "Phase absente ou incohérente",
    "axis": "Axe ambigu ou excitation non confirmée",
    "clock": "Horloge invalide",
    "break": "Interruption",
    "mode": "Mode ou réception incompatible",
    "settings": "Paramètres de balayage ou Nyquist incompatibles",
    "duration": "Balayage incomplet",
    "channels": "Signaux ou unités absents",
    "missing": "Échantillons manquants",
    "few_windows": "Fenêtres insuffisantes",
    "empty": "Aucune raie qualifiée",
}
BINS = {
    **REASONS,
    "outside": "Hors balayage utile",
    "null": "Gain nul",
    "intersection": "Hors intersection",
    "dispersion": "Écart > 15 %",
    "": "Retenue",
}


class SweepThread(QThread):
    def __init__(self, cache, session, analysis) -> None:
        super().__init__()
        self.analysis = analysis
        self.options: dict = {}
        self.contexts: dict = {}
        self.cache = cache
        self.session = session
        self.results = ()
        self.error = ""

    def run(self):
        try:
            self.results = analyze_session(
                self.cache, self.session, self.isInterruptionRequested
            )
            if any(not q.reason for q in self.results):
                self.options, self.contexts = prepare(
                    self.cache,
                    self.session,
                    self.results,
                    self.analysis,
                    self.isInterruptionRequested,
                )
        except InterruptedError:
            self.error = "Analyse annulée"
        except (ValueError, KeyError, OSError) as exc:
            self.error = str(exc)


class ChirpDialog(QDialog):
    def __init__(self, parent, explorer, labels, analysis=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("CHIRP · Répétitions et réponse fréquentielle")
        self.resize(1020, 760)
        self.target = None
        self.labels = labels
        self.results = ()
        self.excluded: set[int] = set()
        self.current = None
        layout = QVBoxLayout(self)
        self.heading = label()
        self.heading.setObjectName("eyebrow")
        self.heading.setText("Recherche des balayages dans la session entière…")
        layout.addWidget(self.heading)
        self.sweeps = table(
            ["Axe inféré", "Rép.", "Début s", "Durée s", "Plage Hz", "Fenêtres", "État"]
        )
        self.sweeps.horizontalHeader().setStretchLastSection(True)
        self.sweeps.currentCellChanged.connect(self.choose)
        layout.addWidget(self.sweeps, 2)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.mode = QComboBox()
        self.mode.addItems(["Répétition sélectionnée", "Référence répétable de l’axe"])
        row.addWidget(self.mode)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.exclude = QPushButton("Exclure de la référence")
        self.exclude.clicked.connect(self.toggle)
        row.addWidget(self.exclude)
        row.addStretch()
        self.jump = QPushButton("Ouvrir le balayage")
        self.jump.clicked.connect(self.open_sweep)
        row.addWidget(self.jump)
        self.window_button = QPushButton("Ouvrir la fenêtre dominante")
        self.window_button.clicked.connect(self.open_window)
        row.addWidget(self.window_button)
        for w in (self.mode, self.exclude, self.jump, self.window_button):
            w.setEnabled(False)
        self.info = label()
        layout.addWidget(self.info)
        self.tabs = QTabWidget()
        self.plot = BodeView()
        self.freq = table(
            [
                "Hz",
                "Gain dB",
                "Phase °",
                "Cohérence",
                "Retard ms",
                "Écart %",
                "Qualification",
            ]
        )
        self.tabs.addTab(self.plot, "Bode · CHIRP")
        self.tabs.addTab(self.freq, "Fréquences")
        self.options: dict = {}
        self.contexts: dict = {}
        self.overlay = Overlay(analysis, BINS)
        self.tabs.addTab(self.overlay, "CHIRP et vol libre")
        self.overlay.selection.currentIndexChanged.connect(self.refresh)
        self.freq.currentCellChanged.connect(self.select_bin)
        self.tabs.currentChanged.connect(self.select_bin)
        layout.addWidget(self.tabs, 5)
        note = label()
        note.setObjectName("muted")
        note.setText(
            "Consigne PID enregistrée → gyro filtré · injection avant le calcul de l’erreur. Le feedforward radio suit une autre voie. Référence expérimentale sans compensation de F ni estimation des marges."
        )
        layout.addWidget(note)
        self.cancelled = False
        self.worker = SweepThread(explorer.cache, explorer.session, analysis)
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def reject(self):
        if self.worker:
            self.cancelled = True
            self.worker.requestInterruption()
            self.heading.setText("Annulation…")
            return
        super().reject()

    def complete(self):
        job = self.worker
        self.worker = None
        job.deleteLater()
        if self.cancelled:
            self.reject()
            return
        self.options, self.contexts = job.options, job.contexts
        self.results = job.results
        if not self.results:
            self.heading.setText(
                job.error or "Aucun balayage CHIRP détecté dans cette session."
            )
            self.plot.display(None, "Aucune référence disponible")
            return
        self.heading.setText(
            job.error
            or f"Session entière · {len(self.results)} passages · axe inféré par la consigne et vérifié par la phase debug · exclusions locales"
        )
        self.sweeps.setRowCount(len(self.results))
        for i, s in enumerate(self.results):
            count = sum(q.axis == s.axis for q in self.results[: i + 1])
            span = f"{s.bounds[0]:.1f}–{s.bounds[1]:.1f}" if s.bounds else "—"
            for j, text in enumerate(
                (
                    self.labels.get(s.axis, "Incertain"),
                    str(count) if s.axis else "—",
                    number(s.start_us / 1e6, 3),
                    number(s.duration, 3),
                    span,
                    str(len(s.starts)) if s.starts is not None else "—",
                    REJECTIONS.get(s.reason, "Incluse"),
                )
            ):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.sweeps.setItem(i, j, item)
        self.sweeps.setCurrentCell(0, 0)

    def choose(self, row, *_):
        if row < 0:
            return
        self.current = self.results[row]
        self.mode.setEnabled(not self.current.reason)
        self.jump.setEnabled(True)
        self.exclude.setEnabled(not self.current.reason)
        self.refresh()

    def toggle(self):
        row = self.sweeps.currentRow()
        self.excluded.symmetric_difference_update({row})
        item = self.sweeps.item(row, 6)
        item.setText("Exclue" if row in self.excluded else "Incluse")
        item.setToolTip(item.text())
        self.refresh()

    def refresh(self):
        s = self.current
        if not s:
            return
        self.exclude.setText(
            "Réintégrer"
            if self.sweeps.currentRow() in self.excluded
            else "Exclure de la référence"
        )
        chosen = [
            q
            for i, q in enumerate(self.results)
            if q.axis == s.axis and not q.reason and i not in self.excluded
        ]
        ref = combine(chosen)
        combined = self.mode.currentIndex() == 1
        curve = ref.curve if combined and ref else None if combined else s.curve
        message = REJECTIONS.get(
            s.reason, "Deux répétitions compatibles sont nécessaires"
        )
        if s.reason:
            curve = None
        self.overlay.display(
            s.axis, curve, chosen if combined else [s], self.options, self.contexts
        )
        self.freq.setRowCount(0)
        self.window_button.setEnabled(False)
        self.plot.display(
            curve, message if curve is None else "Aucune fréquence commune répétable"
        )
        if not curve:
            self.info.setText(message)
            return
        spread = ref.disagreement if ref else np.full(len(curve.frequency), np.nan)
        valid = spread[np.isfinite(spread)]
        delta = (
            f"écart médian {100 * np.median(valid):.1f} %"
            if len(valid)
            else "dispersion indisponible"
        )
        coverage = np.isfinite(curve.transfer).sum()
        self.info.setText(
            f"{len(chosen)} répétitions incluses · {delta} · {coverage}/{len(curve.frequency) - 1} raies retenues · "
            + (
                "cohérence minimale des répétitions"
                if combined
                else f"{s.rejected} rejets d’horloge sur ce passage"
            )
        )
        self.freq.setRowCount(len(curve.frequency) - 1)
        for i, f in enumerate(curve.frequency[1:], 1):
            for col, text in enumerate(
                (
                    number(f, 2),
                    number(curve.gain_db[i], 2),
                    number(curve.phase_deg[i]),
                    number(curve.coherence[i], 3),
                    number(curve.delay_ms[i], 3),
                    number(100 * spread[i]),
                    BINS[curve.reasons[i]],
                )
            ):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                self.freq.setItem(i - 1, col, cell)
        self.freq.setCurrentCell(0, 0)

    def select_bin(self, *_):
        s = self.current
        i = self.freq.currentRow() + 1
        self.window_button.setEnabled(False)
        if (
            not s
            or not i
            or self.tabs.currentIndex() != 1
            or self.mode.currentIndex()
            or s.power is None
        ):
            return
        weights = s.power[:, i]
        if weights.sum() > 0:
            k = int(weights.argmax())
            self.window_button.setEnabled(True)
            self.window_button.setToolTip(
                f"Trame {s.starts[k]} · {weights[k] / weights.sum():.1%} de la puissance d’entrée"
            )

    def open_sweep(self):
        s = self.current
        self.target = (AXES.index(s.axis) if s.axis else None, s.first, s.stop)
        self.accept()

    def open_window(self):
        s = self.current
        k = s.power[:, self.freq.currentRow() + 1].argmax()
        start = int(s.starts[k])
        self.target = (AXES.index(s.axis), start, start + s.size)
        self.accept()

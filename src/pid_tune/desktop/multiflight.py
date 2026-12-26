"""Native comparison of independent selections in the current import batch."""

import numpy as np
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..analysis.multiflight import Selection, compare, delta
from ..blackbox.settings import AXES
from .configuration import ConfigurationDialog, signed, title
from .maneuvers import table
from .response import REASONS, label
from .series import COLORS, Curves, Series
from .spectral_colors import db
from .stop_response import fill
from .witnesses import WitnessDialog

PALETTE = (*COLORS, "#fa8197")


class Worker(QThread):
    def __init__(self, cache, picks, axis, band):
        super().__init__()
        self.args = (cache, picks, axis, *band)
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = compare(*self.args, cancelled=self.isInterruptionRequested)
        except InterruptedError:
            self.error = "Comparaison annulée"
        except (ValueError, OSError, KeyError) as exc:
            self.error = str(exc)


def metrics(r):
    s = r.response.step
    return (
        r.metrics.rms,
        r.metrics.p95_abs,
        r.band_rms,
        r.band_db,
        s.rise_ms if s else None,
        s.overshoot_pct if s else None,
        s.settling_ms if s else None,
    )


def cell(a, b, relative, is_ref):
    if b is None:
        return "—"
    text = f"{b:.5g}"
    if is_ref:
        return text
    diff, pct = delta(a, b, relative)
    if diff is None:
        return text + "   (Δ —)"
    return (
        text
        + "   ("
        + signed(diff)
        + (f" · {pct:+.1f} %" if pct is not None else "")
        + ")"
    )


class MultiDialog(QDialog):
    pairs_changed = Signal()
    open_stop = Signal(object)
    open_proof = Signal(object)

    def __init__(self, parent, cache, flights, active):
        super().__init__(parent)
        self.setWindowTitle("Comparer les vols · Acro libre")
        self.resize(1150, 815)
        self.cache = cache
        self.flights = flights
        self.worker = None
        self.result = None
        self.palette = {}
        layout = QVBoxLayout(self)
        self.controls = QWidget()
        controls = QVBoxLayout(self.controls)
        controls.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.controls)
        self.sessions = table(
            [
                "Inclure",
                "Fichier · session · machine",
                "Début (s)",
                "Fin exclue (s)",
                "Cadence",
                "Profil confirmé",
            ]
        )
        self.sessions.setRowCount(len(flights))
        self.sessions.setMaximumHeight(176)
        self.sessions.setMinimumHeight(113)

        for j, width in ((0, 86), (2, 145), (3, 145), (4, 115), (5, 175)):
            self.sessions.horizontalHeader().setSectionResizeMode(
                j, QHeaderView.ResizeMode.Interactive
            )
            self.sessions.setColumnWidth(j, width)
        controls.addWidget(self.sessions)
        self.checks = []
        self.ranges = []
        initial = [active, next(i for i in range(len(flights)) if i != active)]
        for i, f in enumerate(flights):
            s = f.log
            check = QCheckBox(str(i + 1))
            check.setChecked(i in initial)
            self.checks.append(check)
            self.sessions.setCellWidget(i, 0, check)
            rate = s.get("measured_hz")
            for j, text in (
                (1, title(f)),
                (4, f"{rate:g} Hz" if rate else "Inconnue"),
                (
                    5,
                    f"{f.snapshot.name} · {f.uid[:8]}"
                    if f.uid and f.snapshot
                    else "Non confirmé",
                ),
            ):
                tag = QLabel(text)
                tag.setTextFormat(Qt.TextFormat.PlainText)
                tag.setToolTip(text)
                self.sessions.setCellWidget(i, j, tag)
            ends = []
            for j in (2, 3):
                spin = QDoubleSpinBox()
                spin.setDecimals(6)
                spin.setMaximum(max(0, (s["last_us"] - s["first_us"] + 1) / 1e6))
                spin.setKeyboardTracking(False)
                spin.setValue(0 if j == 2 else spin.maximum())
                spin.valueChanged.connect(self.invalidate)
                self.sessions.setCellWidget(i, j, spin)
                ends.append(spin)
            self.ranges.append(ends)
            check.toggled.connect(self.selection_changed)
        row = QHBoxLayout()
        controls.addLayout(row)
        self.reference = QComboBox()
        self.reference.currentIndexChanged.connect(self.draw)
        self.axis = QComboBox()
        self.axis.addItems(["Roulis", "Tangage", "Lacet"])
        self.axis.currentIndexChanged.connect(self.invalidate)
        self.band = []
        row.addWidget(QLabel("Référence A"))
        row.addWidget(self.reference)
        row.addWidget(self.axis)
        row.addWidget(QLabel("Bande gyro"))
        for value in (20, 500):
            box = QSpinBox()
            box.setRange(1, 50000)
            box.setSuffix(" Hz")
            box.setValue(value)
            box.valueChanged.connect(self.invalidate)
            row.addWidget(box)
            self.band.append(box)
        row.addStretch()
        self.checks_button = QPushButton("Avant/après…")
        self.checks_button.clicked.connect(self.open_checks)
        row.addWidget(self.checks_button)
        self.gestures = QPushButton("Gestes…")
        self.gestures.clicked.connect(self.show_gestures)
        row.addWidget(self.gestures)
        self.settings = QPushButton("Réglages…")
        self.settings.clicked.connect(self.show_settings)
        row.addWidget(self.settings)
        self.run = QPushButton("Comparer")
        self.run.setObjectName("primary")
        self.run.clicked.connect(self.start)
        row.addWidget(self.run)
        self.warning = label()
        layout.addWidget(self.warning)
        self.info = label()
        layout.addWidget(self.info)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 2)
        self.psd = Curves()
        self.transfer = Curves()
        self.step = Curves()
        self.peaks = Curves()
        self.coverage = table(
            [
                "Vol",
                "Durée utile",
                "Hann retenues",
                "Écartées",
                "Welch",
                "Raies valides",
                "Échelon",
            ]
        )
        self.coverage.horizontalHeader().setSectionResizeMode(
            6, QHeaderView.ResizeMode.Interactive
        )
        self.coverage.setColumnWidth(6, 295)
        for widget, name in (
            (self.psd, "Spectres gyro"),
            (self.transfer, "Transfert de Welch"),
            (self.step, "Échelons Wiener"),
            (self.peaks, "Pics mesurés"),
            (self.coverage, "Couverture et refus"),
        ):
            self.tabs.addTab(widget, name)
        self.common = QCheckBox("Fréquences communes")
        self.tabs.setCornerWidget(self.common)
        self.common.toggled.connect(self.draw)
        self.tabs.currentChanged.connect(self.describe)
        self.note = label()
        layout.addWidget(self.note)
        self.grid = table(["Indicateur"])
        self.grid.setMinimumHeight(146)
        layout.addWidget(self.grid, 1)
        self.selection_changed()
        self.reference.setCurrentIndex(self.reference.findData(active))

    def refresh_profiles(self, flights):
        if all(
            (a.uid, a.revision) == (b.uid, b.revision)
            for a, b in zip(self.flights, flights, strict=True)
        ):
            return
        self.flights = flights
        for i, f in enumerate(flights):
            tag = self.sessions.cellWidget(i, 5)
            tag.setText(
                f"{f.snapshot.name} · {f.uid[:8]}"
                if f.uid and f.snapshot
                else "Non confirmé"
            )
            tag.setToolTip(tag.text())
        self.update_warning()

    def selection_changed(self):
        self.invalidate()
        self.selected = [i for i, c in enumerate(self.checks) if c.isChecked()]
        ref = self.reference.currentData()
        self.reference.clear()
        free = [
            c for c in PALETTE if c not in [self.palette.get(i) for i in self.selected]
        ]
        for i, box in enumerate(self.checks):
            chosen = i in self.selected
            box.setEnabled(chosen or len(self.selected) < 4)
            for spin in self.ranges[i]:
                spin.setEnabled(chosen)
            if chosen:
                if i not in self.palette:
                    self.palette[i] = free.pop(0)
                self.reference.addItem(f"Vol {i + 1}", i)
            box.setStyleSheet(
                f"color: {self.palette[i]}; font-weight: bold" if chosen else ""
            )
        self.palette = {i: self.palette[i] for i in self.selected}
        self.reference.setCurrentIndex(max(0, self.reference.findData(ref)))
        self.update_warning()

    def update_warning(self):
        ids = {self.flights[i].uid for i in self.selected}
        warning = (
            "Sélection incomplète"
            if len(self.selected) < 2
            else "Drones distincts"
            if len(ids - {None}) > 1
            else "Identité non confirmée"
            if None in ids
            else "Même profil confirmé"
        )
        self.warning.setText(
            warning
            + " · Comparaison descriptive par classes de gaz, sans appariement des gestes ni des régimes moteur."
        )
        self.run.setEnabled(len(self.selected) >= 2)
        self.checks_button.setEnabled(bool(self.selected))
        self.gestures.setEnabled(len(self.selected) >= 2)
        self.settings.setEnabled(len(self.selected) >= 2)

    def invalidate(self):
        self.result = None
        self.grid.setRowCount(0)
        self.grid.setColumnCount(1)
        self.coverage.setRowCount(0)
        self.note.clear()
        self.info.setText(
            "Sélectionner deux à quatre sessions et ajuster les plages relatives à chaque vol."
        )
        for plot in (self.psd, self.transfer, self.step, self.peaks):
            plot.display([], (), "", "Lancer la comparaison")
        self.describe()

    def open_checks(self):
        from .checks import open_checks

        target = open_checks(
            self,
            self.cache,
            [self.flights[i].log for i in self.selected],
            self.flights[self.reference.currentData()].key,
            self.axis.currentIndex(),
        )

        if target:
            self.accept()
            self.open_proof.emit(target)

    def show_settings(self):
        d = ConfigurationDialog(
            self,
            [self.flights[i] for i in self.selected],
            self.flights[self.reference.currentData()],
        )
        d.exec()
        d.deleteLater()

    def picks(self):
        return [
            Selection(
                self.flights[i].log,
                *(round(spin.value() * 1e6) for spin in self.ranges[i]),
            )
            for i in self.selected
        ]

    def show_gestures(self):
        picks = self.picks()
        ranges = {p.key: p for p in picks}
        if len(ranges) != len(picks) or any(p.start_us >= p.stop_us for p in picks):
            self.info.setText(
                "Sélectionner des sessions distinctes et des plages non vides."
            )
            return
        session = self.flights[self.reference.currentData()].log
        d = WitnessDialog(
            self,
            self.cache,
            session,
            None,
            [p.session for p in picks],
            ranges=ranges,
            axis=AXES[self.axis.currentIndex()],
        )
        d.pairs_changed.connect(self.pairs_changed)
        if d.exec() and d.target:
            self.accept()
            self.open_stop.emit(d.target[1])
        d.deleteLater()

    def start(self):
        if self.worker:
            return
        self.invalidate()
        picks = self.picks()
        self.controls.setEnabled(False)
        self.info.setText("Calcul des plages communes, des spectres et des réponses…")
        self.worker = Worker(
            self.cache, picks, self.axis.currentIndex(), [s.value() for s in self.band]
        )
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def complete(self):
        job = self.worker
        if job is None or self.sender() is not job:
            return
        self.worker = None
        self.controls.setEnabled(True)
        self.result = job.result
        job.deleteLater()
        if job.error:
            self.info.setText(job.error)
        else:
            self.draw()

    def done(self, result):
        if self.worker:
            self.worker.requestInterruption()
            self.worker.wait()
            self.worker.deleteLater()
            self.worker = None
            self.controls.setEnabled(True)
            self.invalidate()
        super().done(result)

    def describe(self):
        tab = self.tabs.currentIndex()
        self.common.setVisible(tab == 1)
        c = self.result
        if not c:
            return
        available = sum(bool(r.response.step) for r in c.results)
        self.note.setText(
            (
                "Hann ≈ 250 ms · recouvrement 50 % · puissance moyenne à poids égal par classe · dB réf. 1 (°/s)²/Hz.",
                f"{np.isfinite(c.transfer[0]).sum()} fréquences communes entre 5 et 100 Hz · lacunes conservées · interpolation complexe entre voisins valides uniquement.",
                f"{available}/{len(c.results)} échelons qualifiés · temps relatif à l’échelon unitaire · voir Couverture et refus.",
                "Consigne, gyro et erreur en °/s · temps relatif au pic d’erreur propre à chaque vol. Les gestes peuvent différer.",
                "Durée hors recouvrements · survoler Hann retenues pour les effectifs par classe · rejets liés à l’horloge, au signal ou aux gaz.",
            )[tab]
        )

    def draw(self):
        c = self.result
        if not c or self.reference.currentData() not in self.selected:
            return
        ref = self.selected.index(self.reference.currentData())
        colors = [self.palette[i] for i in self.selected]
        names = [
            f"Vol {i + 1}" + (" · A" if j == ref else "")
            for j, i in enumerate(self.selected)
        ]
        classes = ", ".join(f"{k * 10}–{k * 10 + 10}" for k in c.gas)
        self.info.setText(
            f"Gaz communs (%) · {classes}    |    Bande {c.edges[0]:g}–{c.edges[-1]:g} Hz    |    Valeur (écart à A · variation relative)"
        )
        lines = []
        native = []
        max_hz = 10.0
        steps = []
        peaks = []
        rows = []
        for j, r in enumerate(c.results):
            color = colors[j]
            lines.append(
                Series((c.edges[1:] + c.edges[:-1]) / 2, (db(r.density),), color)
            )
            t = r.trace
            peaks.append(
                Series(t.time_ms, (t.target, t.gyro, t.target - t.gyro), color)
            )
            response = r.response
            s = response.spectrum
            if self.common.isChecked():
                freq, h = c.frequency, c.transfer[j]
            else:
                mask = (s.frequency >= 5) & (s.frequency <= 100)
                freq, h = s.frequency[mask], s.transfer[mask]
            if np.isfinite(h).any():
                end = int(np.flatnonzero(np.isfinite(h))[-1]) + 1
                max_hz = max(max_hz, float(freq[end - 1]) * 1.05)
                native.append(
                    Series(
                        freq[:end], (abs(h[:end]), np.angle(h[:end], deg=True)), color
                    )
                )
            if response.step:
                steps.append(
                    Series(
                        np.arange(len(response.curve)) * 1000 / s.rate,
                        (response.curve,),
                        color,
                        response.blocks,
                    )
                )
            rows.append(
                [
                    names[j],
                    f"{r.metrics.duration_us / 1e6:.3f} s",
                    str(r.windows),
                    str(r.excluded),
                    f"{len(s.starts)} × {s.size / s.rate * 1000:.1f} ms",
                    str(s.accepted.sum()),
                    REASONS.get(response.refusal, "Qualifié"),
                ]
            )
        self.psd.display(lines, ("PSD dB",), "Hz", "", bounds=(c.edges[0], c.edges[-1]))
        self.transfer.display(
            native,
            ("Gain", "Phase °"),
            "Hz",
            "Aucune fréquence qualifiée sur cette sélection",
            bounds=(5, min(100, max_hz)),
        )
        self.step.display(
            steps,
            ("Réponse",),
            "ms",
            "Aucun échelon qualifié · voir Couverture et refus",
        )
        self.peaks.display(
            peaks, ("Consigne", "Gyro", "Erreur"), "ms", "", bounds=(-100, 100)
        )
        fill(self.coverage, rows)
        self.coverage.resizeRowsToContents()
        grid = self.grid
        grid.setColumnCount(len(names) + 1)
        grid.setHorizontalHeaderLabels(["Indicateur", *names])
        labels = [
            "Erreur RMS (°/s)",
            "Erreur P95 (°/s)",
            "Gyro bande (°/s RMS)",
            "Puissance bande (dB)",
            "Montée (ms)",
            "Dépassement (%)",
            "Stabilisation (ms)",
        ]
        fill(
            grid,
            [
                [
                    name,
                    *(
                        cell(values[ref], v, k not in (3, 5), j == ref)
                        for j, v in enumerate(values)
                    ),
                ]
                for k, (name, values) in enumerate(
                    zip(
                        labels,
                        zip(*(metrics(r) for r in c.results), strict=True),
                        strict=True,
                    )
                )
            ],
        )
        for j, color in enumerate(colors):
            self.coverage.item(j, 0).setForeground(QColor(color))
            self.coverage.item(j, 2).setToolTip(
                "\n".join(
                    f"{k * 10}–{k * 10 + 10} % · {n} fenêtres"
                    for k, n in zip(c.gas, c.results[j].class_counts, strict=True)
                )
            )
            for k in range(grid.rowCount()):
                grid.item(k, j + 1).setForeground(QColor(color))
        self.describe()

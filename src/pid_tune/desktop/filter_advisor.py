"""Static stage sensitivity and measured motor/constant spectral tracks."""

from dataclasses import replace

import numpy as np
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..advisor.filters import DEFAULT_DELAY_MS, DEFAULT_LOSS_DB, envelope
from ..analysis.chain import chain
from ..blackbox.settings import AXES
from .events import NAMES
from .maneuvers import table
from .response import label
from .stop_response import fill

TEXT = {
    "unsupported_firmware": "Révision de firmware non modélisée",
    "invalid_clock": "Horloge invalide",
    "no_free_flight": "Aucun segment Acro libre",
    "disabled": "Désactivé",
    "unknown_rate": "Cadence inconnue",
    "dynamic": "Coupure dynamique",
    "unsupported_stage": "Étage non modélisé",
    "no_spectrum": "Spectre absent",
    "no_telemetry": "eRPM ou pôles manquants",
    "no_throttle": "Classes de gaz insuffisantes",
    "no_track": "Aucune piste retenue",
    "in_band": "Dans la plage",
    "outside_band": "Hors plage",
    "unknown": "Réglage incomplet",
    "uncovered_rank": "Rang non couvert",
    "fade": "Zone progressive",
    "above_max": "Au-dessus du plafond",
    "below_min": "Sous le minimum",
    "configured_rank": "Rang configuré",
}
LABELS = {
    "gyro_lpf1": "Gyro LPF 1",
    "gyro_lpf2": "Gyro LPF 2",
    "dterm_lpf1": "D LPF 1",
    "dterm_lpf2": "D LPF 2",
    "rpm": "RPM",
    "dyn_notch": "Dynamic Notch",
}


class FilterPanel(QWidget):
    def __init__(self, advisor):
        super().__init__()
        self.advisor = advisor
        self.stages = {s.key: s for s in chain(advisor.session).stages}
        layout = QVBoxLayout(self)
        self.title = label()
        layout.addWidget(self.title)
        budgets = QHBoxLayout()
        layout.addLayout(budgets)

        def spin(title, value, unit):
            budgets.addWidget(QLabel(title))
            box = QDoubleSpinBox()
            box.setAccessibleName(title)
            box.setSuffix(unit)
            box.setValue(value)
            box.setSingleStep(value / 2)
            box.valueChanged.connect(self.recalculate)
            budgets.addWidget(box)
            return box

        self.delay = spin("Retard supplémentaire à 0 Hz", DEFAULT_DELAY_MS, " ms")
        self.loss = spin("Perte maximale d’atténuation", DEFAULT_LOSS_DB, " dB")
        self.objective = QComboBox()
        self.objective.setAccessibleName("Objectif de simulation")
        self.objective.addItems(
            [
                "Explorer les deux sens",
                "Atténuer le pic sélectionné de",
                "Réduire le retard à 0 Hz de",
            ]
        )
        budgets.addWidget(self.objective)
        self.amount = QDoubleSpinBox()
        self.amount.setAccessibleName("Effet minimal simulé")
        self.amount.setDecimals(3)
        self.amount.setMinimum(0.001)
        self.amount.hide()
        self.amount.valueChanged.connect(self.recalculate)
        self.objective.currentIndexChanged.connect(self.change_goal)
        budgets.addWidget(self.amount)
        self.grid = table(
            [
                "Étage",
                "Type",
                "Cadence",
                "Actuel",
                "Plage simulée",
                "Écart en Hz",
                "Entrée",
            ]
        )
        self.grid.currentCellChanged.connect(self.choose)
        layout.addWidget(self.grid, 2)
        variant = QHBoxLayout()
        layout.addLayout(variant)
        self.detail = label()
        variant.addWidget(self.detail, 1)
        self.cutoff = QSpinBox()
        self.cutoff.setAccessibleName("Coupure à simuler")
        self.cutoff.setSuffix(" Hz")
        self.cutoff.valueChanged.connect(self.preview)
        variant.addWidget(self.cutoff)
        self.trial = QPushButton("Simuler la variante…")
        self.trial.clicked.connect(self.open_trial)
        variant.addWidget(self.trial)
        layout.addWidget(
            QLabel("Pistes persistantes · comparaison avec le réglage enregistré")
        )
        self.tracks = table(
            [
                "Filtre",
                "Axe",
                "Réglage",
                "Piste",
                "Pic en Hz",
                "Classes",
                "Vérification",
            ]
        )
        self.tracks.currentCellChanged.connect(self.track_changed)
        layout.addWidget(self.tracks, 3)
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.info = label()
        bottom.addWidget(self.info, 1)
        self.jump = QPushButton("Voir les trames")
        self.jump.clicked.connect(
            lambda: advisor.jump(self.peaks[self.tracks.currentRow()]["reference"])
        )
        bottom.addWidget(self.jump)
        self.clear()

    def clear(self, message=""):
        self.rows = []
        self.peaks = []
        self.grid.setRowCount(0)
        self.tracks.setRowCount(0)
        self.choose(-1)
        self.info.clear()
        self.title.setText(message)

    def present(self, report, axis):
        self.clear()
        data = report["plan"]["filters"]
        if data["reason"]:
            self.title.setText(TEXT[data["reason"]])
            return
        self.title.setText(
            "Simulation des étages isolés · Limites d’essai modifiables, communes aux trois axes. Ces plages ne sont pas validées en vol."
        )
        self.context = report["context"]
        self.axes = []
        self.rows = data["stages"]
        lines = []
        for r in data["notches"]:
            if axis and r["axis"] != axis:
                continue
            for p in r["peaks"] or [None]:
                self.axes.append(r["axis"])
                self.peaks.append(p)
                lines.append(
                    [
                        LABELS[r["stage"]],
                        NAMES[r["axis"]],
                        r["setting"],
                        (p["rule"].upper() if p["motor"] else "Fixe") if p else "—",
                        f"{p['frequency_hz']:.1f}" if p else "—",
                        f"{p['classes']}/{p['eligible']}" if p else "—",
                        TEXT[p["coverage"] if p else r["reason"]],
                    ]
                )
        fill(self.tracks, lines)
        self.tracks.selectRow(next((i for i, p in enumerate(self.peaks) if p), 0))

    def change_goal(self, index):
        self.amount.setVisible(index != 0)
        self.amount.setSuffix(" dB" if index == 1 else " ms")
        self.amount.setSingleStep(0.1 if index == 1 else 0.01)
        self.amount.setValue(0.5 if index == 1 else 0.01)
        self.recalculate()

    def track_changed(self, index, *_):
        if index < 0:
            return
        previous = getattr(self, "axis", None)
        self.axis = self.axes[index]
        self.reference = self.context.get(self.axis, {}).get("trial_reference")
        if (
            self.objective.currentIndex() == 1
            or self.grid.rowCount() == 0
            or previous != self.axis
        ):
            self.recalculate()
        self.preview()

    def recalculate(self):
        if not self.rows:
            return
        selected = self.grid.currentRow()
        self.ranges = []
        lines = []
        for r in self.rows:
            s = self.stages[r["stage"]]
            entry = [
                LABELS[s.key],
                s.kind,
                f"{s.rate:g} Hz" if s.rate else "—",
                s.setting,
            ]
            sim = None
            if r["simulation"]:
                goal = self.objective.currentIndex()
                options = {}
                if goal == 1:
                    i = self.tracks.currentRow()
                    peak = self.peaks[i] if i >= 0 else None
                    if not peak or peak["frequency_hz"] >= s.rate / 2:
                        lines.append([*entry, "Pic indisponible", "—", "—"])
                        self.ranges.append(None)
                        continue
                    options = {
                        "reduction_db": self.amount.value(),
                        "peak_hz": peak["frequency_hz"],
                    }
                elif goal == 2:
                    options = {"advance_ms": self.amount.value()}
                sim = envelope(s, self.delay.value(), self.loss.value(), **options)
                if sim is None:
                    lines.append([*entry, "Aucun cran", "—", "—"])
                    self.ranges.append(None)
                    continue
                entry.extend(
                    [
                        f"{sim['lower']}–{sim['upper']} Hz",
                        f"{sim['delta_lower']:+} à {sim['delta_upper']:+}",
                        "Théorie seule"
                        if not self.reference or not r["replay"][self.axis]["field"]
                        else NAMES[self.axis],
                    ]
                )
            else:
                entry.extend([TEXT[r["reason"]], "—", "—"])
            lines.append(entry)
            self.ranges.append(sim)
        self.grid.setRowCount(0)
        fill(self.grid, lines)
        self.grid.selectRow(
            selected
            if selected >= 0
            else next((i for i, r in enumerate(self.ranges) if r), 0)
        )

    def choose(self, index, *_):
        self.stage = None
        self.detail.clear()
        sim = self.ranges[index] if index >= 0 else None
        self.cutoff.setEnabled(bool(sim))
        self.cutoff.setVisible(bool(sim))
        self.trial.setEnabled(bool(sim))
        if not sim and index >= 0 and self.rows[index]["simulation"]:
            self.detail.setText(
                "Objectif inaccessible dans les limites choisies ou pic absent."
            )
        if sim:
            row = self.rows[index]
            self.stage = self.stages[row["stage"]]
            self.cutoff.setRange(sim["lower"], sim["upper"])
            self.cutoff.setValue(self.stage.cutoff)
            entry = row["replay"][self.axis]
            replay = entry["reason"] or entry["field"]
            if not self.reference:
                replay = "Aucune fenêtre de rejeu sur cet axe"
            suggestion = ""
            if h := row.get("hypothesis"):
                suggestion = f"Confiance faible · {h['current']} → {h['value']} Hz ({h['delta']:+d} Hz), pic à {h['evidence']['frequency_hz']:.0f} Hz. "
            self.detail.setText(
                f"{suggestion}{NAMES[self.axis]} · {replay} · Retard initial à 0 Hz {sim['baseline_delay_ms']:.3f} ms"
            )
        self.preview()

    def preview(self, *_):
        index = self.tracks.currentRow()
        peak = self.peaks[index] if 0 <= index < len(self.peaks) else None
        self.jump.setEnabled(bool(peak))
        self.info.clear()
        if not peak:
            return
        text = peak["detail"] + " · " + peak["source"]
        stage = self.stage
        hz = peak["frequency_hz"]
        if stage and hz < stage.rate / 2:
            f = np.array([hz])
            b = replace(stage, cutoff=self.cutoff.value())
            delta = 20 * np.log10(abs(b.transfer(f)[0] / stage.transfer(f)[0]))
            text += f" · Variation théorique du gain de {LABELS[stage.key]} à cette fréquence {delta:+.2f} dB"
        self.info.setText(text)

    def open_trial(self):
        from .trial import TrialDialog

        d = TrialDialog(self, self.advisor.session, self.stage, self.advisor.explorer)
        d.reference = self.reference or ""
        d.replay_label = "Rejouer le plus long segment Acro"
        d.run_button.setText(d.replay_label)
        d.run_button.setToolTip(
            "Uniquement dans la sélection active, sur le plus long intervalle Acro continu."
        )
        d.axis.setCurrentIndex(AXES.index(self.axis))
        d.cutoff.setValue(self.cutoff.value())
        peak = self.peaks[self.tracks.currentRow()]
        if peak and peak["frequency_hz"] < self.stage.rate / 2:
            center = round(peak["frequency_hz"])
            d.low.setValue(max(0, center - 20))
            d.high.setValue(min(d.high.maximum(), center + 20))
        d.refresh()
        d.exec()
        d.deleteLater()

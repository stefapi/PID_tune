"""Local hypothesis on a single recorded stage, isolated from the flight profile."""

from math import ceil

import numpy as np
from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..analysis.chain import LEGACY, chain
from ..analysis.explorer import Traces
from ..analysis.navigation import Selection
from ..analysis.trial import attenuation, inlet, replay, theoretical, trial
from .response import label
from .series import COLORS, Curves, Series


class ReplayThread(QThread):
    def __init__(self, cache, session, reference, axis, test):
        super().__init__()
        self.cache, self.session, self.reference = cache, session, reference
        self.axis, self.test = axis, test
        self.result = None
        self.error = ""

    def run(self):
        try:
            name = inlet(self.session, self.test.reference, self.axis)
            data = Traces(self.cache / self.session["arrow"], self.session, [name])
            selected = Selection.decode(self.reference, data)
            first, stop = data.interval(selected.start, selected.end)
            self.result = replay(
                data, self.axis, first, stop, self.test, self.isInterruptionRequested
            )
        except InterruptedError:
            self.error = "Rejeu annulé"
        except (ValueError, KeyError, OSError) as exc:
            self.error = str(exc)


class TrialDialog(QDialog):
    def __init__(self, parent, session, stage, explorer=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Essai statique · Simulation hors ligne")
        self.resize(930, 660)
        self.session = session
        self.stage = stage
        self.cache = explorer.cache if explorer else None
        self.reference = explorer.reference() if explorer else ""
        self.worker: ReplayThread | None = None
        self.test = None
        layout = QVBoxLayout(self)
        heading = label()
        heading.setObjectName("eyebrow")
        branch = "Gyro" if stage.key.startswith("gyro") else "D"
        heading.setText(
            f"{branch} · {stage.name}    /    {stage.rate:g} Hz    /    Nyquist {stage.rate / 2:g} Hz    /    Simulation locale sans écriture"
        )
        layout.addWidget(heading)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.kind = QComboBox()
        legacy = chain(session).layout is LEGACY
        self.kind.addItems(["PT1"] if legacy else ["PT1", "PT2", "PT3"])

        def spin(title, minimum, maximum, value):
            text = label()
            text.setText(title)
            controls.addWidget(text)
            box = QSpinBox()
            box.setRange(minimum, maximum)
            box.setSuffix(" Hz")
            box.setValue(value)
            controls.addWidget(box)
            return box

        limit = int(stage.rate / 2)
        controls.addWidget(self.kind)
        self.cutoff = spin(
            "Variante",
            1,
            min(255 if legacy else 65535, ceil(stage.rate / 2) - 1),
            stage.cutoff,
        )
        self.low = spin("Bande", 0, limit - 1, min(80, limit // 2))
        self.high = spin("à", 1, limit, min(300, limit))
        self.reset = QPushButton("Réinitialiser")
        self.reset.clicked.connect(self.restore)
        controls.addWidget(self.reset)
        self.legend = label()
        layout.addWidget(self.legend)
        self.plot = Curves()
        layout.addWidget(self.plot, 1)
        self.summary = label()
        layout.addWidget(self.summary)
        row = QHBoxLayout()
        self.axis = QComboBox()
        self.axis.addItems(["Roulis", "Tangage", "Lacet"])
        if explorer:
            self.axis.setCurrentIndex(explorer.axis.currentIndex())
        self.replay_label = "Rejouer la plage de Courbes"
        self.run_button = QPushButton(self.replay_label)
        self.run_button.clicked.connect(self.start)
        row.addWidget(self.axis)
        row.addWidget(self.run_button)
        self.status = label()
        row.addWidget(self.status, 1)
        layout.addLayout(row)
        note = label()
        note.setObjectName("muted")
        note.setText(
            "Théorie de l’étage isolé · puissance d’entrée uniforme sur la bande. Les autres filtres et la boucle PID sont exclus des courbes. Aucune conclusion sur la stabilité, la chauffe ou la trajectoire."
        )
        layout.addWidget(note)
        self.inputs = (
            self.kind,
            self.cutoff,
            self.low,
            self.high,
            self.axis,
            self.reset,
        )
        self.kind.currentIndexChanged.connect(self.refresh)
        self.axis.currentIndexChanged.connect(self.refresh)
        for box in (self.cutoff, self.low, self.high):
            box.valueChanged.connect(self.refresh)
        self.restore()

    def restore(self):
        limit = int(self.stage.rate / 2)
        self.low.setValue(min(80, limit // 2))
        self.high.setValue(min(300, limit))
        self.kind.setCurrentText(self.stage.kind)
        self.cutoff.setValue(self.stage.cutoff)
        self.refresh()

    def refresh(self):
        self.test = None
        self.run_button.setEnabled(False)
        self.legend.clear()
        self.summary.clear()
        try:
            test = trial(
                self.session,
                self.stage.key,
                self.kind.currentText(),
                self.cutoff.value(),
                self.low.value(),
                self.high.value(),
            )
        except ValueError as exc:
            self.plot.display([], (), "", str(exc))
            self.status.setText(str(exc))
            return
        self.test = test
        a, b = test.reference, test.variant
        hz = np.linspace(test.low, test.high, 1025)
        lines = [
            Series(hz, theoretical(s, hz), color) for s, color in zip((a, b), COLORS)
        ]
        self.plot.display(lines, ("Attén. dB", "Phase °", "Retard ms"), "Hz", "")
        self.legend.setText(
            f"Turquoise · Référence {a.kind} à {a.cutoff} Hz      /      Orange · Variante {b.kind} à {b.cutoff} Hz"
        )
        left, right = (attenuation(s, test.low, test.high) for s in (a, b))
        d, e = (line.rows[2][512] for line in lines)
        self.summary.setText(
            f"Atténuation sur {test.low}–{test.high} Hz    {left:.2f} → {right:.2f} dB    (Δ {right - left:+.2f} dB)\nRetard de groupe à {hz[512]:g} Hz    {d:.3f} → {e:.3f} ms    (Δ {e - d:+.3f} ms)"
        )
        try:
            field = inlet(self.session, a, self.axis.currentIndex())
            if not self.reference:
                raise ValueError("Sélection indisponible")
        except ValueError as exc:
            self.status.setText(f"Théorie seule · {exc}")
            return
        self.status.setText(
            f"Rejeu disponible · entrée {field} · tous modes de la sélection"
        )
        self.run_button.setEnabled(True)

    def start(self):
        if self.worker:
            self.worker.requestInterruption()
            return
        for control in self.inputs:
            control.setEnabled(False)
        self.run_button.setText("Annuler")
        self.status.setText("Simulation des deux scénarios…")
        self.worker = ReplayThread(
            self.cache,
            self.session,
            self.reference,
            self.axis.currentIndex(),
            self.test,
        )
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def complete(self):
        job = self.worker
        self.worker = None
        for control in self.inputs:
            control.setEnabled(True)
        self.run_button.setText(self.replay_label)
        result = job.result
        job.deleteLater()
        if not result:
            self.status.setText("Théorie seule · " + job.error)
            return
        a, b = result.power
        message = f"Simulation · {result.windows} fenêtres · amorce exclue de {result.warmup} trames\nPuissance résiduelle {a:.4g} → {b:.4g} (°/s)²"
        if result.derivative:
            a, b = result.derivative
            message += f"\nD avant gain · {a:.4g} → {b:.4g} (°/s²)²"
        else:
            message += "\nD indisponible · chaîne aval incomplète"
        self.status.setText(message)

    def reject(self):
        if self.worker:
            self.worker.requestInterruption()
            return
        super().reject()

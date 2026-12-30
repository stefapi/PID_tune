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

from pid_tune import i18n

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
            self.error = i18n.text("Replay canceled")
        except (ValueError, KeyError, OSError) as exc:
            self.error = str(exc)


class TrialDialog(QDialog):
    def __init__(self, parent, session, stage, explorer=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Static test · Offline simulation"))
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
        branch = i18n.text("Gyro") if stage.key.startswith("gyro") else "D"
        heading.setText(
            i18n.text(
                "{0} · {1}    /    {2} Hz    /    Nyquist {3} Hz / Local simulation without writing"
            ).format(
                f"{branch}", f"{stage.name}", f"{stage.rate:g}", f"{stage.rate / 2:g}"
            )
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
            i18n.text("Variant"),
            1,
            min(255 if legacy else 65535, ceil(stage.rate / 2) - 1),
            stage.cutoff,
        )
        self.low = spin(i18n.text("Band"), 0, limit - 1, min(80, limit // 2))
        self.high = spin(i18n.text("at"), 1, limit, min(300, limit))
        self.reset = QPushButton(i18n.text("Reset"))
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
        self.axis.addItems(
            [
                i18n.text("Roll"),
                i18n.text("Pitch"),
                i18n.text("Yaw"),
            ]
        )
        if explorer:
            self.axis.setCurrentIndex(explorer.axis.currentIndex())
        self.replay_label = i18n.text("Replay the range of Curves")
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
            i18n.text(
                "Isolated stage model · uniform input power across the band. Other filters and the PID loop are excluded from curves. No conclusions on stability, heating or trajectory."
            )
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
        self.plot.display(
            lines,
            (
                i18n.text("Atten. dB"),
                i18n.text("Phase °"),
                i18n.text("Delay ms"),
            ),
            "Hz",
            "",
        )
        self.legend.setText(
            i18n.text(
                "Teal · Reference {0} at {1} Hz / Orange · Variant {2} at {3} Hz"
            ).format(f"{a.kind}", f"{a.cutoff}", f"{b.kind}", f"{b.cutoff}")
        )
        left, right = (attenuation(s, test.low, test.high) for s in (a, b))
        d, e = (line.rows[2][512] for line in lines)
        self.summary.setText(
            i18n.text(
                "Attenuation at {0}–{1} Hz    {2} → {3} dB (Δ {4} dB)\nGroup delay at {5} Hz    {6} → {7} ms (Δ {8} ms)"
            ).format(
                f"{test.low}",
                f"{test.high}",
                f"{left:.2f}",
                f"{right:.2f}",
                f"{right - left:+.2f}",
                f"{hz[512]:g}",
                f"{d:.3f}",
                f"{e:.3f}",
                f"{e - d:+.3f}",
            )
        )
        try:
            field = inlet(self.session, a, self.axis.currentIndex())
            if not self.reference:
                raise ValueError(i18n.text("Selection not available"))
        except ValueError as exc:
            self.status.setText(i18n.text("Theory alone · {0}").format(f"{exc}"))
            return
        self.status.setText(
            i18n.text(
                "Replay available · entrance {0} · all methods of selection"
            ).format(f"{field}")
        )
        self.run_button.setEnabled(True)

    def start(self):
        if self.worker:
            self.worker.requestInterruption()
            return
        for control in self.inputs:
            control.setEnabled(False)
        self.run_button.setText(i18n.text("Cancel"))
        self.status.setText(i18n.text("Simulation of both scenarios..."))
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
            self.status.setText(i18n.text("Theory alone · ") + job.error)
            return
        a, b = result.power
        message = i18n.text(
            "Simulation · {0} windows · excluded warm-up of {1} frames\nResidual power {2} → {3} (°/s)²"
        ).format(f"{result.windows}", f"{result.warmup}", f"{a:.4g}", f"{b:.4g}")
        if result.derivative:
            a, b = result.derivative
            message += i18n.text("\nD before gain · {0} → {1} (°/s²)²").format(
                f"{a:.4g}", f"{b:.4g}"
            )
        else:
            message += i18n.text("\nD unavailable · incomplete downstream chain")
        self.status.setText(message)

    def reject(self):
        if self.worker:
            self.worker.requestInterruption()
            return
        super().reject()

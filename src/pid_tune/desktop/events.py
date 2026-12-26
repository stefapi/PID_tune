"""Browse input events without changing the PID tracking selection."""

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..analysis.events import analyze_session
from ..analysis.navigation import Selection
from ..blackbox.settings import AXES
from .maneuvers import number, table
from .response import label
from .stop_response import ResponseDialog, status
from .timeline import Overview

KINDS = {"stop": "Arrêt", "reverse": "Inversion", "throttle": "Variation de gaz"}
NAMES = {"roll": "Roulis", "pitch": "Tangage", "yaw": "Lacet", "gas": "Gaz"}
STATES = {
    "low": "Gaz bas",
    "held": "Maintenus",
    "variable": "Variables",
    "unknown": "Inconnus",
    "recovery": "Reprise",
}
MESSAGES = {
    "missing": "Consignes et gaz indisponibles ou unités inconnues.",
    "clock": "Horloge invalide · consulter les trames dans Courbes.",
    "excluded": "Aucun segment Acro libre utilisable.",
    "empty": "Aucun mouvement aux seuils du profil · les courbes restent disponibles.",
}


class EventStrip(Overview):
    """Markers share the frame scale and drag selection of the session strip."""

    picked = Signal(int)

    def __init__(self):
        super().__init__(compact=True)
        self.setFixedHeight(86)
        self.rows = []
        self.current = -1
        self.setToolTip(
            "Acro en turquoise, CHIRP en violet, exclusions en gris. Cliquer sur un repère pour sélectionner le geste. Glisser pour ouvrir une plage."
        )

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.session:
            return
        p = QPainter(self)
        width = self.width()
        for lane, name in enumerate(KINDS.values()):
            y = 34 + lane * 17
            p.fillRect(0, y, width, 16, QColor("#121d30"))
            p.setPen(QColor("#a4b2c6"))
            p.drawText(3, y + 13, name)
        for i, e in enumerate(self.rows):
            x = int(width * e.anchor / self.session["frames"])
            y = 34 + tuple(KINDS).index(e.kind) * 17
            color = "#5de0cb" if e.direction > 0 else "#ffba62"
            if i == self.current:
                p.fillRect(x - 3, y, 7, 16, QColor("#ffffff"))
            p.fillRect(x - 1, y + 2, 3, 12, QColor(color))
        p.end()

    def mouseReleaseEvent(self, event):
        x = round(event.position().x())
        lane = int((event.position().y() - 34) // 17)
        if self.drag is not None and abs(self.drag - x) <= 3 and 0 <= lane < len(KINDS):
            self.drag = None
            candidates = [
                (abs(e.anchor * self.width() / self.session["frames"] - x), i)
                for i, e in enumerate(self.rows)
                if e.kind == tuple(KINDS)[lane]
            ]
            if candidates:
                distance, row = min(candidates)
                if distance <= 9:
                    self.picked.emit(row)
            return
        super().mouseReleaseEvent(event)


class EventWorker(QThread):
    def __init__(self, explorer, analyze=analyze_session):
        super().__init__()
        self.analyze = analyze
        self.cache = explorer.cache
        self.session = explorer.session
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = self.analyze(
                self.cache, self.session, self.isInterruptionRequested
            )
        except InterruptedError:
            self.error = "Détection annulée"
        except (ValueError, OSError, KeyError) as exc:
            self.error = str(exc)


class EventsPanel(QWidget):
    finished = Signal()
    open_explorer = Signal()

    def __init__(self, explorer):
        super().__init__()
        self.explorer = explorer
        self.worker = None
        self.result = None
        self.rows = []
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        self.status = label()
        self.status.setObjectName("eyebrow")
        header.addWidget(self.status, 1)
        self.scan = QPushButton("Détecter les gestes")
        self.scan.clicked.connect(self.start)
        header.addWidget(self.scan)
        layout.addLayout(header)
        self.strip = EventStrip()
        self.strip.picked.connect(lambda row: self.grid.setCurrentCell(row, 0))
        self.strip.selected.connect(self.open_range)
        layout.addWidget(self.strip)
        filters = QHBoxLayout()
        layout.addLayout(filters)

        def combo(title, items):
            box = QComboBox()
            box.addItem(title, None)
            for key, name in items.items():
                box.addItem(name, key)
            filters.addWidget(box)
            return box

        self.kind = combo("Tous les gestes", KINDS)
        self.axis = combo("Tous les axes", NAMES)
        self.direction = combo("Tous les sens", {1: "Positif", -1: "Négatif"})
        self.gas = combo("Tous les gaz", STATES)
        self.measurement = combo(
            "Mesures",
            {
                "complete": "Arrêts complets",
                "partial": "Arrêts partiels",
                "rebound": "Excursion inverse ≥ 10 ms",
                "contact": "Borne moteur",
            },
        )
        self.order = combo(
            "Chronologie", {"peak": "Amplitude ↓", "duration": "Durée ↓"}
        )
        self.filters = (
            self.kind,
            self.axis,
            self.direction,
            self.gas,
            self.order,
            self.measurement,
        )
        for box in self.filters:
            box.currentIndexChanged.connect(self.refresh)
        reset = QPushButton("Réinitialiser")
        reset.clicked.connect(self.reset)
        filters.addWidget(reset)
        self.grid = table(
            [
                "Passage",
                "t₀ (s)",
                "Geste",
                "Axe",
                "Sens",
                "Amplitude",
                "Durée (ms)",
                "Gaz",
                "Réponse",
            ]
        )
        self.grid.currentCellChanged.connect(self.select)
        self.grid.cellDoubleClicked.connect(self.open_event)
        layout.addWidget(self.grid, 1)
        self.detail = label()
        layout.addWidget(self.detail)
        row = QHBoxLayout()
        self.previous = QPushButton("‹ Précédent")
        self.next = QPushButton("Suivant ›")
        self.previous.clicked.connect(lambda: self.move(-1))
        self.next.clicked.connect(lambda: self.move(1))
        self.jump = QPushButton("Ouvrir dans Courbes")
        self.jump.clicked.connect(self.open_event)
        row.addWidget(self.previous)
        row.addWidget(self.next)
        row.addStretch()
        self.inspect = QPushButton("Mesures…")
        self.inspect.clicked.connect(self.inspect_event)
        row.addWidget(self.inspect)
        row.addWidget(self.jump)
        layout.addLayout(row)
        self.bind()

    def bind(self):
        if self.worker:
            self.worker.requestInterruption()
        self.result = None
        self.strip.session = self.explorer.session
        self.strip.selection = None
        self.strip.update()
        self.reset()

    def reset(self):
        for box in self.filters:
            box.blockSignals(True)
            box.setCurrentIndex(0)
            box.blockSignals(False)
        self.refresh()

    def start(self):
        if self.worker or not self.explorer.session:
            return
        self.scan.setEnabled(False)
        self.worker = EventWorker(self.explorer)
        self.worker.finished.connect(self.complete)
        self.worker.start()
        self.status.setText("Recherche sur toute la session…")

    def complete(self):
        job = self.worker
        self.worker = None
        self.scan.setEnabled(True)
        if job.session is self.explorer.session:
            self.result = job.result
            self.refresh()
            if job.error:
                self.status.setText(job.error)
        job.deleteLater()
        self.finished.emit()

    def refresh(self):
        self.grid.setRowCount(0)
        self.rows = []
        self.strip.rows = self.rows
        self.select(-1)
        result = self.result
        if result is None:
            self.status.setText(
                "Session entière · Acro libre hors CHIRP · détection sur les consignes"
            )
            return
        gas = self.gas.currentData()
        for e in result.events:
            if any(
                box.currentData() not in (None, value)
                for box, value in zip(
                    self.filters[:3], (e.kind, e.axis, e.direction), strict=True
                )
            ):
                continue
            if (
                gas
                and gas != (e.gas.state if e.gas else "unknown")
                and not (gas == "recovery" and e.gas and e.gas.recovery)
            ):
                continue
            mode = self.measurement.currentData()
            r = e.response
            if mode and (
                not r
                or not {
                    "complete": r.complete,
                    "partial": not r.complete,
                    "rebound": r.inverse_held,
                    "contact": bool(r.contacts),
                }[mode]
            ):
                continue
            self.rows.append(e)
        if self.order.currentIndex() == 1:
            self.rows.sort(key=lambda e: (e.axis == "gas", -e.amplitude))
        elif self.order.currentIndex() == 2:
            self.rows.sort(key=lambda e: -e.duration_ms)
        passages = len({e.passage for e in self.rows})
        message = MESSAGES.get(
            result.status,
            f"{len(self.rows)} / {len(result.events)} événements · {passages} passages · Acro libre",
        )
        if result.missing:
            message += " · indisponible(s) " + " / ".join(
                NAMES[k] for k in result.missing
            )
        self.status.setText(message)
        self.grid.setRowCount(len(self.rows))
        for i, e in enumerate(self.rows):
            state = STATES[e.gas.state if e.gas else "unknown"]
            if e.gas and e.gas.recovery:
                state += " + reprise"
            fields = (
                str(e.passage),
                f"{e.at_us / 1e6:.4f}",
                KINDS[e.kind],
                NAMES[e.axis],
                "+" if e.direction > 0 else "−",
                f"{e.amplitude:.1f} " + ("pts" if e.axis == "gas" else "°/s"),
                number(e.duration_ms),
                state,
                status(e),
            )
            for j, text in enumerate(fields):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                self.grid.setItem(i, j, cell)
        if self.rows:
            self.grid.setCurrentCell(0, 0)

    def select(self, row, *_):
        valid = 0 <= row < len(self.rows)
        self.previous.setEnabled(valid and row > 0)
        self.next.setEnabled(valid and row + 1 < len(self.rows))
        self.jump.setEnabled(valid)
        self.inspect.setEnabled(
            valid and bool(self.rows[row].response or self.rows[row].bands)
        )
        self.strip.current = row if valid else -1
        self.strip.selection = self.rows[row].view if valid else None
        self.strip.update()
        self.detail.clear()
        if not valid:
            return
        e = self.rows[row]
        extra = [f"t₀ · trame {e.anchor} · {e.at_us / 1e6:.6f} s"]
        if e.kind == "stop":
            extra.append(
                "Pic → retour au neutre" + (" · plateau ≥ 10 ms" if e.plateau else "")
            )
        elif e.kind == "reverse":
            extra.append(
                f"Seuil opposé {number(-e.direction * e.opposite)} °/s · décalage gyro {number(e.gyro_delay_ms)} ms"
            )
        else:
            extra.append(
                f"Variation {e.direction * e.amplitude:+.1f} points · trames {e.first}–{e.stop - 1}"
            )
        if e.gas:
            extra.append(
                f"Gaz min. {number(e.gas.minimum)} % · moyenne avant {number(e.gas.before)} %"
            )
        if e.partial:
            extra.append("Contexte partiel")
        others = [
            NAMES[q.axis]
            for q in self.result.events
            if q.passage == e.passage and q is not e
        ]
        if others:
            extra.append("Simultané avec " + " / ".join(others))
        self.detail.setText(" · ".join(extra))

    def move(self, step):
        self.grid.setCurrentCell(self.grid.currentRow() + step, 0)

    def open_range(self, first, stop):
        self.open_explorer.emit()
        self.explorer.show_frames(first, stop)

    def inspect_event(self):
        event = self.rows[self.grid.currentRow()]
        dialog = ResponseDialog(self, event, NAMES)
        if (
            dialog.exec()
            and self.grid.currentRow() >= 0
            and self.rows[self.grid.currentRow()] is event
        ):
            motor = dialog.motor.currentData() if event.response else None
            self.open_event(motor=motor)
        dialog.deleteLater()

    def open_event(self, *_, motor=None):
        row = self.grid.currentRow()
        if row < 0:
            return
        e = self.rows[row]
        self.open_explorer.emit()
        data = self.explorer.plot.traces
        if data is None:
            return
        i = AXES.index(e.axis) if e.axis in AXES else 0
        names = [
            f"setpoint[{i}]",
            f"gyroADC[{i}]",
            f"error[{i}]",
            "setpoint[3]",
            "motorMargin",
        ]
        if e.axis == "gas":
            names = [
                "setpoint[3]",
                "motorMargin",
                *(
                    f"{field}[{n}]"
                    for n in range(3)
                    for field in ("setpoint", "gyroADC")
                ),
            ]
        pins = (e.anchor,)
        if motor:
            names.append(motor)
        if e.response and e.response.command is not None:
            command_frame = int(
                data.time.searchsorted(e.at_us + round(e.response.duration_ms * 1000))
            )
            pins = (e.anchor, command_frame)
        a, b = e.view
        ref = Selection(
            int(data.x[a]),
            int(data.x[b - 1]) + 1,
            pins,
            i,
            "Événement",
            tuple(names),
        )
        self.explorer.restore(ref.encode(data))

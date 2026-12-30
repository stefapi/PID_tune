"""Read-only comparison of pilot inputs preceding two stops."""

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from ..analysis.release import release
from ..analysis.witness_inputs import GRID_US
from ..analysis.witnesses import LIMITS, compare
from .health import card
from .navigation import caption
from .series import Curves, Series
from .welcome import paragraph
from .witnesses import AXIS_NAMES, REASONS, REGIMES

COLORS = ("#ffba62", "#5de0cb")


def fmt(value, digits=1):
    return "—" if value is None else f"{value:.{digits}f}".replace(".", ",")


def profile(detail):
    stop = detail.stop
    if not stop or not stop.inputs.series:
        return None
    primary, _, _, throttle = stop.inputs.series
    return Series(
        GRID_US / 1000,
        (np.asarray(primary) * stop.identity.direction, np.asarray(throttle)),
        COLORS[detail.side],
        dashed=bool(detail.side),
    )


class CommandPlot(Curves):
    def tick_count(self, start, end):
        return 5

    def background_guides(self, p, left, width, start, end):
        lo, hi = self.scale_lines[0].rows[0]
        if hi <= lo:
            return
        height = (self.height() - 28) / 2
        for time, level, color in self.markers:
            x = left + width * (time - start) / (end - start)
            y = 7 + (hi - level) * (height - 14) / (hi - lo)
            p.setPen(QPen(QColor(color), 1, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(x, y), QPointF(x, height))
            p.setPen(QPen(QColor(color), 2))
            p.setBrush(QColor("#121d30"))
            p.drawEllipse(QPointF(x, y), 5, 5)

    def show_profiles(self, lines, markers):
        self.markers = markers
        self.scale_lines = []
        if lines:
            primary = np.concatenate([line.rows[0] for line in lines])
            self.scale_lines = [
                Series(
                    np.array([-150, 0]),
                    (
                        np.array([min(0, primary.min()), max(0, primary.max())]),
                        np.array([0, 100]),
                    ),
                )
            ]
        self.display(lines, ("Consigne °/s", "Gaz %"), "ms", "Consignes incomplètes")


class GestureOverlay(QDialog):
    def __init__(self, parent, row, selected):
        super().__init__(parent)
        self.setWindowTitle("Comparer les gestes")
        self.resize(1010, 680)
        self.selected = selected
        self.others = [d for d in row.details if d.side != selected.side]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)
        layout.addWidget(
            caption("CALIBRATION PERSONNELLE   /   COMPARER LES GESTES", "step")
        )
        top = QHBoxLayout()
        top.addWidget(
            caption(
                f"{AXIS_NAMES[row.axis]} · Vol {selected.side + 1} à {fmt(selected.seconds, 3)} s",
                "cardTitle",
            )
        )
        top.addStretch()
        top.addWidget(caption(f"Comparer avec le vol {2 - selected.side}", "muted"))
        self.choice = QComboBox()
        self.choice.setAccessibleName("Arrêt de l’autre vol")
        self.choice.addItem(
            "Choisir un arrêt" if self.others else "Aucun arrêt sur cet axe"
        )
        for i, d in enumerate(self.others, 1):
            label = f"{fmt(d.seconds, 3)} s · {fmt(d.peak)} °/s"
            if d.seconds == selected.partner:
                label += " · Paire retenue"
                self.choice.addItem(label)
                self.choice.setCurrentIndex(i)
            else:
                self.choice.addItem(label)
        self.choice.setEnabled(bool(self.others))
        top.addWidget(self.choice)
        layout.addLayout(top)
        self.status = paragraph("")
        self.status.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.status)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        graph = card(body, "Commandes avant l’arrêt", 3)
        legend = QHBoxLayout()
        self.labels = []
        for color in COLORS:
            label = caption("", "muted")
            label.setStyleSheet(f"color:{color}")
            legend.addWidget(label)
            self.labels.append(label)
        graph.addLayout(legend)
        self.plot = CommandPlot()
        self.plot.setAccessibleName(
            "Consigne signée et gaz des 150 dernières millisecondes"
        )
        graph.addWidget(self.plot, 1)
        graph.addWidget(
            paragraph(
                "Les cercles marquent 50 % du pic. Le temps zéro correspond à l’entrée de la consigne dans la zone neutre."
            )
        )
        self.timing = paragraph("")
        self.timing.setStyleSheet(
            "background:#0d1521; border-radius:8px; padding:10px; color:#e4edfa"
        )
        graph.addWidget(self.timing)
        right = card(body, "Écarts entre les gestes", 2)
        self.values = []
        for name in (
            "Pic de consigne",
            "Durée",
            "Gaz moyens",
            "Régime de gaz",
            "Écart RMS des consignes",
        ):
            right.addWidget(caption(name, "muted"))
            value = paragraph("")
            right.addWidget(value)
            self.values.append(value)
        right.addStretch()
        self.reason = paragraph("")
        right.addWidget(self.reason)
        actions = QHBoxLayout()
        actions.addStretch()
        close = QPushButton("Retour aux gestes")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        layout.addLayout(actions)
        self.choice.currentIndexChanged.connect(self.draw)
        self.draw()

    def draw(self):
        index = self.choice.currentIndex()
        origin = self.selected
        other = self.others[index - 1] if index > 0 else None
        lines = []
        for label in self.labels:
            label.clear()
        for d in (origin, other):
            if d is None:
                continue
            line = profile(d)
            mark = "━━" if d.side == 0 else "┄┄"
            label = f"{mark} Vol {d.side + 1} · {fmt(d.seconds, 3)} s"
            if line is None:
                label += " · indisponible"
            else:
                lines.append(line)
            self.labels[d.side].setText(label)
        self.show_timing(lines, origin, other)
        if other is None:
            self.status.setText(
                "Arrêt seul · Choisissez un geste de l’autre vol pour visualiser les écarts."
                if self.others
                else "Aucun arrêt à comparer dans l’autre vol sur cet axe."
            )
            for label in self.values:
                label.setText("—")
            self.reason.setText(
                "Les courbes représentent les commandes du pilote. Le gyroscope ne participe pas à cette vue."
            )
            return
        retained = origin.partner == other.seconds and other.partner == origin.seconds
        self.status.setText(
            "Paire retenue · Ces deux arrêts comptent pour une seule correspondance."
            if retained
            else "Comparaison manuelle · Ces deux arrêts ne sont pas appariés ensemble. La sélection ne modifie pas le bilan."
        )
        a, b = (
            (origin.stop, other.stop) if origin.side == 0 else (other.stop, origin.stop)
        )
        result = compare(a, b, confirmed=True)
        for label, delta, limit, unit in zip(
            self.values[:3],
            (result.peak_pct, result.duration_ms, result.gas_points),
            LIMITS,
            ("%", "ms", "pts"),
            strict=True,
        ):
            label.setText(
                f"{fmt(delta)} {unit}   /   limite {limit:g} {unit}"
                if delta is not None
                else "Indisponible"
            )
            label.setStyleSheet(
                "color:#ffc067"
                if delta is None or delta > limit + 1e-9
                else "color:#71dcbe"
            )
        self.values[3].setText(
            f"Vol 1 · {REGIMES[a.gas_state]}   /   Vol 2 · {REGIMES[b.gas_state]}"
        )
        if len(lines) == 2:
            delta = lines[0].rows[0] - lines[1].rows[0]
            rms = float(np.sqrt(np.mean(delta**2)))
            self.values[4].setText(f"{fmt(rms)} °/s sur 150 ms · indicatif")
        else:
            self.values[4].setText("Indisponible")
        if result.refusals:
            reason = " · ".join(REASONS[k] for k in result.refusals)
        elif not a.inputs.series or not b.inputs.series:
            reason = "Consignes incomplètes."
        elif retained:
            reason = "Sens, pic, durée et gaz compatibles."
        else:
            reason = "Critères affichés compatibles. Les exclusions de paires, les fenêtres de réponse et les autres correspondances restent à vérifier."
        self.reason.setText(reason)

    def show_timing(self, lines, origin, other):
        profiles = sorted(
            (d for d in (origin, other) if d is not None), key=lambda d: d.side
        )
        markers = []
        text = []
        times = []
        for detail in profiles:
            result = release(detail.stop)
            mid = result.half_ms
            if mid is not None:
                markers.append((mid, detail.peak / 2, COLORS[detail.side]))
                times.append(mid)
            half = f"{fmt(mid)} ms" if mid is not None else "—"
            duration = (
                f"{fmt(result.duration_ms)} ms"
                if result.duration_ms is not None
                else "—"
            )
            text.append(
                f"Vol {detail.side + 1}   ·   50 % à {half}   ·   Durée de 80 à 20 %  {duration}"
            )
        self.plot.show_profiles(lines, markers)
        if len(times) == 2 and origin.peak * other.peak > 0:
            delta = times[1] - times[0]
            if abs(delta) < 1:
                text.append("Passages à 50 % espacés de moins de 1 ms.")
            else:
                earlier = 1 if delta > 0 else 2
                text.append(
                    f"Le vol {earlier} passe à 50 % environ {fmt(abs(delta))} ms plus tôt par rapport au neutre."
                )
        if any("—" in line for line in text):
            text.append("Tiret · Passage absent, ambigu ou données incomplètes.")
        self.timing.setText("\n".join(text))

"""Guided comparison of positive and negative stops within a single session."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QTabBar, QVBoxLayout

from ..analysis.asymmetry import analyze
from ..analysis.before_after import GRID
from ..blackbox.settings import AXES
from .analysis_dialog import AnalysisDialog, Worker
from .before_after import HELP, METRICS, number
from .context_advice import AdviceBar, direction_evidence
from .health import card
from .navigation import caption
from .series import COLORS, Series
from .stop_plot import StopPlot
from .welcome import paragraph
from .witnesses import AXIS_NAMES


class Asymmetry(AnalysisDialog):
    def __init__(self, parent, cache, session, axis):
        super().__init__(parent)
        self.setWindowTitle("Asymétries · Arrêts en Acro libre")
        self.resize(1040, 755)
        self.worker = Worker(self, analyze, cache, session)
        self.worker.finished.connect(self.finished_analysis)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        layout.addWidget(caption("DIAGNOSTIC   /   ASYMÉTRIES", "step"))
        layout.addWidget(
            caption(
                "Le drone s’arrête-t-il de la même façon dans les deux sens ?",
                "cardTitle",
            )
        )
        layout.addWidget(
            paragraph(
                f"{session['file']} · Session {session['index']} · Les signes suivent la consigne Betaflight."
            )
        )
        self.mode = QTabBar()
        for key in AXES:
            self.mode.addTab(AXIS_NAMES[key])
        self.mode.setCurrentIndex(AXES.index(axis) if axis in AXES else 0)
        self.mode.setEnabled(False)
        layout.addWidget(self.mode)
        self.message = paragraph(
            "Recherche de gestes opposés à vitesse, durée et gaz similaires…"
        )
        self.message.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.message)
        metrics = QHBoxLayout()
        self.fields = []
        for i, (label, _) in enumerate(METRICS):
            box = card(metrics, label, 1)
            box.itemAt(0).widget().setToolTip(HELP[i])
            sides = QHBoxLayout()
            fields = []
            for sign, color in zip(("Positif", "Négatif"), COLORS[:2], strict=True):
                column = QVBoxLayout()
                column.addWidget(caption(sign, "muted"))
                field = caption("—", "entryTitle")
                field.setAccessibleName(sign)
                field.setStyleSheet(f"color:{color}")
                fields.append(field)
                column.addWidget(field)
                sides.addLayout(column, 1)
            box.addLayout(sides)
            delta = caption("Écart médian · —", "muted")
            box.addWidget(delta)
            self.fields.append((*fields, delta))
        layout.addLayout(metrics)
        line = QHBoxLayout()
        self.pair = QComboBox()
        self.pair.setAccessibleName("Médianes ou paire de gestes opposés")
        line.addWidget(self.pair, 1)
        for text, color in zip(
            ("●  Sens positif", "●  Sens négatif"), COLORS[:2], strict=True
        ):
            legend = caption(text, "entryTitle")
            legend.setStyleSheet(f"color:{color}")
            line.addWidget(legend)
        self.plot = StopPlot()
        line.addWidget(self.plot.zoom)
        layout.addLayout(line)
        layout.addWidget(self.plot, 1)
        layout.addWidget(
            paragraph(
                "Les courbes sont orientées dans le sens du geste. Sous zéro, le drone repart en sens inverse. Les cartes résument toutes les paires. L’écart médian est calculé paire par paire, sens positif moins sens négatif."
            )
        )
        self.close_button = QPushButton("Annuler")
        self.close_button.clicked.connect(self.reject)
        self.advice = AdviceBar(self, getattr(parent, "host", parent), session)
        layout.addLayout(self.advice)
        self.mode.currentChanged.connect(self.draw)
        self.pair.currentIndexChanged.connect(self.trace)
        self.pair.setEnabled(False)
        self.plot.display([], (), "", "Analyse en cours")

    def finished_analysis(self):
        if not self.worker.result:
            self.plot.display([], (), "", "Aucune courbe disponible")
        super().finished_analysis()

    def draw(self):
        axis = AXES[self.mode.currentIndex()]
        data = self.worker.result[axis]
        self.result = data.result
        self.advice.update_evidence(direction_evidence(axis, data))
        count = self.result.count if self.result else 0
        text = (
            f"Arrêts exploitables · {data.positive} positifs et {data.negative} négatifs   ·   "
            + ("1 paire retenue" if count == 1 else f"{count} paires retenues")
        )
        if not count:
            text += ". " + data.reason
        elif count < 5:
            text += (
                ". Peu de gestes comparables. Répétez les manœuvres avant de conclure."
            )
        else:
            text += ". Un écart ne suffit pas à identifier une cause mécanique ou un réglage."
        self.message.setText(text)
        differences = data.differences()
        for i, (plus, minus, delta) in enumerate(self.fields):
            a, b = self.result.metrics[i] if count else (None, None)
            unit = METRICS[i][1]
            plus.setText(number(a) + unit if a is not None else "—")
            minus.setText(number(b) + unit if b is not None else "—")
            diff = differences[i]
            suffix = " pts" if i == 0 else unit
            delta.setText(
                "Écart médian · "
                + (
                    ("+" if diff > 0 else "") + number(diff) + suffix
                    if diff is not None
                    else "—"
                )
            )
        with QSignalBlocker(self.pair):
            self.pair.clear()
            self.pair.addItem("Courbes médianes" if count else "Aucune paire")
            if count:
                for i, (a, b) in enumerate(self.result.pairs, 1):
                    self.pair.addItem(
                        f"Paire {i}   ·   + à {number(a.relative_s)} s   /   − à {number(b.relative_s)} s"
                    )
        self.pair.setEnabled(bool(count))
        self.trace(0)

    def trace(self, index):
        if not self.result or index < 0:
            self.plot.display([], (), "", "Aucun arrêt apparié sur cet axe")
            return
        curves = (
            self.result.curves
            if index == 0
            else [s.curve for s in self.result.pairs[index - 1]]
        )
        self.plot.stops(
            [
                Series(GRID, (curve,), color)
                for curve, color in zip(curves, COLORS[:2], strict=True)
            ],
            ("Positif", "Négatif"),
        )

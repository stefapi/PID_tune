"""Read-only native viewer for the V11 research CSV."""

import csv
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QGridLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

LABELS = {
    "tracking": "Suivi temporel",
    "acro": "Suivi Acro",
    "band": "Bande 5–60 Hz",
    "rise": "Temps à 90 %",
    "overshoot": "Dépassement",
    "tail": "Erreur tardive",
    "noise": "Sensibilité au bruit",
    "dterm": "Effort D",
}
AXES = {"roll": "Roulis", "pitch": "Tangage", "yaw": "Lacet"}
CHOICES = {"balanced": "Équilibre", "quiet": "Bruit", "tracking": "Suivi"}
ALIGN = Qt.AlignmentFlag.AlignCenter


def unit(k):
    return "pt" if k in ("overshoot", "tail") else "%"


class Plot(QWidget):
    clicked = Signal(int)
    points: dict[int, QPointF]
    rows: list[dict]

    def __init__(self):
        super().__init__()
        self.setMinimumSize(450, 330)
        self.rows = []
        self.points = {}
        self.selected = 0
        self.x = "tracking"
        self.y = "overshoot"

    def mousePressEvent(self, event):
        for j, pos in self.points.items():
            if (event.position() - pos).manhattanLength() < 15:
                self.clicked.emit(j)
                break

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.points = {}
        if not self.rows:
            p.drawText(self.rect(), ALIGN, "Réponse de référence non identifiable")
            return
        w, h = self.width() - 86, self.height() - 94

        def transform(key, left, size):
            values = [float(r[key]) for r in self.rows] + [0.0]
            a, b = min(values), max(values)
            pad = max(0.15 * (b - a), 0.05)
            return lambda v: left + size * (v - a + pad) / (b - a + 2 * pad)

        x = transform(self.x, 60, w)
        y = transform(self.y, h + 42, -h)
        p.setPen(QColor("#263b54"))
        p.drawText(
            0,
            0,
            self.width(),
            30,
            ALIGN,
            "↑ " + LABELS[self.y] + " (" + unit(self.y) + ")",
        )
        p.drawText(
            0,
            h + 62,
            self.width(),
            28,
            ALIGN,
            LABELS[self.x] + " (" + unit(self.x) + ") →",
        )
        p.fillRect(60, 42, w, h, QColor("#f0f4f8"))
        p.setPen(QPen(QColor("#9aabba"), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(60, y(0)), QPointF(60 + w, y(0)))
        p.drawLine(QPointF(x(0), 42), QPointF(x(0), 42 + h))
        p.setPen(QColor("#53647a"))
        for k, pos, vertical in ((self.x, x, False), (self.y, y, True)):
            values = [float(r[k]) for r in self.rows] + [0.0]
            for v in {min(values), max(values)}:
                left, top = (
                    (0, int(pos(v)) - 12) if vertical else (int(pos(v)) - 29, h + 42)
                )
                p.drawText(left, top, 58, 24, ALIGN, f"{v:.2f}")
        for j, r in enumerate(self.rows):
            point = QPointF(x(float(r[self.x])), y(float(r[self.y])))
            # Keep overlapping labels selectable and mark the true coordinate.
            origin = point
            for radius in (0, 28, 56, 84):
                for dx, dy in (
                    (1, 0),
                    (0, 1),
                    (-1, 0),
                    (0, -1),
                    (1, 1),
                    (-1, 1),
                    (-1, -1),
                    (1, -1),
                ):
                    point = origin + QPointF(radius * dx, radius * dy)
                    if (
                        74 <= point.x() <= w + 46
                        and 56 <= point.y() <= h + 28
                        and all(
                            (point - pos).manhattanLength() > 33
                            for pos in self.points.values()
                        )
                    ):
                        break
                else:
                    continue
                break
            if point != origin:
                p.setPen(QPen(QColor("#697c90"), 1))
                p.drawLine(origin, point)
                p.setBrush(QColor("#697c90"))
                p.drawEllipse(origin, 2, 2)
            self.points[j] = point
            if j == self.selected:
                p.setPen(QPen(QColor("#ed922a"), 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(point, 14, 14)
            color = (
                "#263b54"
                if r["candidate"] == "0"
                else "#008573"
                if r["compact"] == "1"
                else "#346bbb"
            )
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawEllipse(point, 10, 10)
            p.setPen(QColor("white"))
            p.drawText(
                int(point.x()) - 11, int(point.y()) - 11, 22, 22, ALIGN, r["candidate"]
            )


class Viewer(QWidget):
    def __init__(self, path):
        super().__init__()
        with path.open(encoding="utf-8") as f:
            self.data = list(csv.DictReader(f))
        self.setWindowTitle("PID Tune · V11 — Fronts de Pareto")
        self.setStyleSheet(
            "QWidget{background:white;color:#24374c;font-size:13px} QComboBox{padding:6px;border:1px solid #becbd9} QHeaderView::section{background:#edf3f7;padding:6px;border:0} QTableWidget{gridline-color:#e4e9ef;selection-background-color:#fff1d8;selection-color:#24374c}"
        )
        layout = QGridLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(
            QLabel("<h2>V11 · Compromis PID sur l’AOS Mini</h2>"), 0, 0, 1, 3
        )
        self.flight = QComboBox()
        for name in dict.fromkeys(r["target"] for r in self.data):
            self.flight.addItem(name)
        self.axis = QComboBox()
        self.axis.addItems(list(AXES.values()))
        self.horizontal, self.vertical = QComboBox(), QComboBox()
        for box in (self.horizontal, self.vertical):
            box.addItems(list(LABELS.values()))
        self.vertical.setCurrentIndex(4)
        for col, box in enumerate(
            (self.flight, self.axis, self.horizontal, self.vertical)
        ):
            layout.addWidget(box, 1, col)
        self.info = QLabel()
        layout.addWidget(self.info, 2, 0, 1, 4)
        self.plot = Plot()
        layout.addWidget(self.plot, 3, 0, 1, 2)
        self.table = QTableWidget(len(LABELS), 3)
        self.table.setHorizontalHeaderLabels(["Gain simulé", "Sources", "Test"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumWidth(440)
        layout.addWidget(self.table, 3, 2, 1, 2)
        self.choice = QComboBox()
        self.status = QLabel()
        layout.addWidget(self.choice, 4, 0, 1, 2)
        layout.addWidget(self.status, 4, 2, 1, 2)
        layout.addWidget(
            QLabel(
                "0 = réglage enregistré   ·   Bleu = front à huit critères   ·   Vert = front regroupé   ·   Anneau orange = sélection"
            ),
            5,
            0,
            1,
            4,
        )
        layout.addWidget(
            QLabel(
                "Un gain positif est favorable. Les résultats du test sont simulés sur le vol réservé. Aucun réglage à appliquer."
            ),
            6,
            0,
            1,
            4,
        )
        self.flight.currentIndexChanged.connect(self.refresh)
        self.axis.currentIndexChanged.connect(self.refresh)
        self.horizontal.currentIndexChanged.connect(self.axes)
        self.vertical.currentIndexChanged.connect(self.axes)
        self.choice.currentIndexChanged.connect(self.select)
        self.plot.clicked.connect(self.choice.setCurrentIndex)
        self.refresh()
        self.resize(1100, 640)

    def axes(self):
        self.plot.x = list(LABELS)[self.horizontal.currentIndex()]
        self.plot.y = list(LABELS)[self.vertical.currentIndex()]
        self.plot.update()

    def refresh(self):
        rows = [
            r
            for r in self.data
            if r["target"] == self.flight.currentText()
            and AXES[r["axis"]] == self.axis.currentText()
        ]
        self.plot.rows = [
            r
            for r in rows
            if r["front"] == "1"
            or (r["candidate"] == "0" and r["baseline_valid"] == "1")
        ]
        self.info.setText(
            f"{len(rows) - 1} alternatives étudiées · {sum(r['candidate'] != '0' for r in self.plot.rows)} sur le front · Choisir un point ou un candidat dans la liste."
        )
        self.choice.clear()
        for r in self.plot.rows:
            preferences = ", ".join(CHOICES[k] for k in r["preferences"].split())
            self.choice.addItem("N° " + r["candidate"] + "   " + preferences)
        self.choice.setCurrentIndex(
            next(
                (
                    i
                    for i, r in enumerate(self.plot.rows)
                    if "balanced" in r["preferences"]
                ),
                0,
            )
        )
        self.select(self.choice.currentIndex())

    def select(self, j):
        self.plot.selected = j
        self.plot.update()
        self.table.clearContents()
        if j < 0:
            self.status.setText("Comparaison indisponible")
            return
        r = self.plot.rows[j]
        for i, k in enumerate(LABELS):
            self.table.setItem(i, 0, QTableWidgetItem(LABELS[k]))
            for col, prefix in enumerate(("", "test_"), 1):
                v = float(r[prefix + k] or 0)
                item = QTableWidgetItem(f"{v:+.3f} {unit(k)}")
                item.setForeground(
                    QColor("#008573" if v > 0 else "#bd4833" if v < 0 else "#53647a")
                )
                item.setTextAlignment(ALIGN)
                self.table.setItem(i, col, item)
        self.status.setText(
            "Référence"
            if r["candidate"] == "0"
            else "Test · contrainte physique dépassée"
            if r["test_admissible"] == "0"
            else "Test · limites de perte respectées"
            if r["test_budget"] == "1"
            else "Test · limite de perte dépassée"
        )


if __name__ == "__main__":
    app = QApplication(sys.argv)
    viewer = Viewer(Path(__file__).resolve().parents[1] / "doc/pareto.csv")
    viewer.show()
    sys.exit(app.exec())

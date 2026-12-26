"""Blackbox session overview in frame space, including discontinuities."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

CATEGORIES = [
    ("Acro libre", "#5de0cb"),
    ("CHIRP confirmé", "#9d96ff"),
    ("CHIRP incertain", "#ffbe75"),
    ("Exclu", "#526681"),
]


class Overview(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(92)
        self.session: dict = {}
        self.setAccessibleName("Répartition des trames de vol")

    def paintEvent(self, event):
        if not self.session:
            return
        painter = QPainter(self)
        width = self.width()
        scale = width / self.session["frames"]
        painter.fillRect(0, 8, width, 30, QColor(CATEGORIES[3][1]))
        for s in self.session["flight_segments"]:
            category = 3
            if s["chirp_requested"]:
                category = 1 if s["chirp_confirmed"] else 2
            elif not s["excluded"]:
                category = 0
            x = s["start"] * scale
            painter.fillRect(
                QRectF(x, 8, max(1, s["end"] * scale - x), 30),
                QColor(CATEGORIES[category][1]),
            )
        painter.setPen(QColor("#101724"))
        for cut in self.session["interruptions"]:
            pos = int(cut["frame"] * scale)
            painter.drawLine(pos, 6, pos, 40)
        font = painter.font()
        font.setPixelSize(12)
        painter.setFont(font)
        for i, (name, color) in enumerate(CATEGORIES):
            left = i * width // 4
            painter.fillRect(left, 59, 9, 9, QColor(color))
            painter.setPen(QColor("#c1cee1"))
            painter.drawText(
                left + 15, 51, width // 4 - 15, 24, Qt.AlignmentFlag.AlignVCenter, name
            )
        painter.end()

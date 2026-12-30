"""Blackbox session overview in frame space, including discontinuities."""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from pid_tune import i18n

CATEGORIES = [
    (i18n.text("Free Acro"), "#5de0cb"),
    (i18n.text("CHIRP confirmed"), "#9d96ff"),
    (i18n.text("Uncertain CHIRP"), "#ffbe75"),
    (i18n.text("Excluded"), "#526681"),
]


class Overview(QWidget):
    selected = Signal(int, int)

    def __init__(self, compact: bool = False) -> None:
        super().__init__()
        self.compact = compact
        self.selection: tuple[int, int] | None = None
        self.drag: int | None = None
        self.setFixedHeight(34 if compact else 92)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(
            i18n.text("Click to open a segment · Slide to frame a frame range")
        )
        self.session: dict = {}
        self.setAccessibleName(i18n.text("Distribution of flight frames"))

    def frame(self, x: float) -> int:
        n = self.session["frames"]
        return max(0, min(n - 1, int(x * n / self.width())))

    def mousePressEvent(self, event):
        if (
            self.session
            and (self.compact or event.position().y() <= 42)
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.drag = round(event.position().x())

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            a, b = sorted((self.frame(self.drag), self.frame(event.position().x())))
            self.selection = (a, b + 1)
            self.update()

    def mouseReleaseEvent(self, event):
        if self.drag is None or not self.session:
            return
        x = event.position().x()
        start = self.drag
        self.drag = None
        if abs(x - start) <= 3:
            frame = self.frame(x)
            for s in self.session["flight_segments"]:
                if s["start"] <= frame < s["end"]:
                    self.selected.emit(s["start"], s["end"])
                    break
        else:
            a, b = sorted((self.frame(start), self.frame(x)))
            self.selected.emit(a, b + 1)

    def paintEvent(self, event):
        if not self.session:
            return
        painter = QPainter(self)
        width = self.width()
        scale = width / self.session["frames"]
        height = 18 if self.compact else 30
        painter.fillRect(0, 8, width, height, QColor(CATEGORIES[3][1]))
        for s in self.session["flight_segments"]:
            category = 3
            if s["chirp_requested"]:
                category = 1 if s["chirp_confirmed"] else 2
            elif not s["excluded"]:
                category = 0
            x = s["start"] * scale
            painter.fillRect(
                QRectF(x, 8, max(1, s["end"] * scale - x), height),
                QColor(CATEGORIES[category][1]),
            )
        painter.setPen(QColor("#101724"))
        for cut in self.session["interruptions"]:
            pos = int(cut["frame"] * scale)
            painter.drawLine(pos, 6, pos, 10 + height)
        if self.selection:
            a, b = self.selection
            painter.setPen(QColor("#ffffff"))
            painter.drawRect(
                QRectF(a * scale, 5, max(1, (b - a) * scale - 1), height + 5)
            )
        if self.compact:
            painter.end()
            return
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

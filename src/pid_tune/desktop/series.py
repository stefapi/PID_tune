"""Common-scale plots for native samples and estimates, without gap filling."""

from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from pid_tune import i18n

COLORS = ("#5de0cb", "#ffba62", "#baabff")


@dataclass(frozen=True)
class Series:
    x: np.ndarray
    rows: tuple[np.ndarray, ...]
    color: str = COLORS[0]
    blocks: np.ndarray | None = None
    dashed: bool = False


class Curves(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(190)
        self.lines: list[Series] = []
        self.labels: tuple[str, ...] = ()
        self.scale_lines: list[Series] = []
        self.unit = ""
        self.empty = ""

    def display(self, lines, labels, unit, empty, bounds=None):
        self.bounds = bounds
        self.lines = lines
        self.labels = labels
        self.unit = unit
        self.empty = empty
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), QColor("#121d30"))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.lines:
                self.draw(painter)
            else:
                painter.setPen(QColor("#c1cee1"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.empty)

    def background_guides(self, p, left, width, start, end):
        pass

    def x_geometry(self):
        left = 95
        return left, max(1, self.width() - left - 48)

    def tick_count(self, start, end):
        return 4 if start < 0 else 5

    def tick_label(self, value):
        return f"{value:.3g} {self.unit}"

    def draw(self, p):
        left, w = self.x_geometry()
        h = (self.height() - 28) / len(self.labels)
        start = min(line.x[0] for line in self.lines)
        end = max(line.x[-1] for line in self.lines)
        if self.bounds is not None:
            start, end = self.bounds
        span = max(end - start, 1e-9)
        self.background_guides(p, left, w, start, end)
        ticks = self.tick_count(start, end)
        for j in range(ticks + 1):
            pos = int(left + j * w / ticks)
            p.setPen(QColor("#2a3952"))
            p.drawLine(pos, 0, pos, self.height() - 26)
            p.setPen(QColor("#b8c5d9"))
            p.drawText(
                pos - 30,
                self.height() - 7,
                self.tick_label(start + span * j / ticks),
            )
        if start < 0 < end:
            p.setPen(QPen(QColor("#8b9db6"), 1, Qt.PenStyle.DashLine))
            pos = int(left - start * w / span)
            p.drawLine(pos, 0, pos, self.height() - 26)
        for i, name in enumerate(self.labels):
            top = i * h
            values = [line.rows[i] for line in (self.scale_lines or self.lines)]
            values.extend(
                line.blocks.ravel() for line in self.lines if line.blocks is not None
            )
            values = [y for y in values if np.isfinite(y).any()]
            if not values:
                p.setPen(QColor("#b8c5d9"))
                p.drawText(6, int(top + h / 2), name)
                p.drawText(
                    left + 8,
                    int(top + h / 2),
                    i18n.text("Unavailable in this band"),
                )
                continue
            lo = min(float(np.nanmin(y)) for y in values)
            hi = max(float(np.nanmax(y)) for y in values)
            if name == i18n.text("Coherence"):
                lo, hi = 0, 1
            elif name == i18n.text("Gain"):
                lo, hi = min(lo, 0.95), max(hi, 1.05)
            elif name == i18n.text("Phase °"):
                lo, hi = min(lo, -5), max(hi, 5)
            elif hi - lo < 1e-4:
                hi += 0.01
                lo -= 0.01
            p.setPen(QColor("#b8c5d9"))
            p.drawText(6, int(top + 15), f"{hi:.4g}")
            p.drawText(6, int(top + h / 2 + 5), name)
            p.drawText(6, int(top + h - 4), f"{lo:.4g}")

            def screen(a, top=top, hi=hi, lo=lo):
                return top + 7 + (hi - a) * (h - 14) / (hi - lo)

            for line in self.lines:
                px = left + (line.x - start) * w / span
                y = line.rows[i]
                blocks = line.blocks
                color = QColor(line.color)
                if blocks is not None:
                    high = screen(blocks.max(axis=0))
                    low = screen(blocks.min(axis=0))
                    p.setPen(Qt.PenStyle.NoPen)
                    shade = QColor(color)
                    shade.setAlpha(64)
                    p.setBrush(shade)
                    p.drawPolygon(
                        QPolygonF(
                            [QPointF(a, b) for a, b in zip(px, high, strict=True)]
                            + [
                                QPointF(a, b)
                                for a, b in zip(px[::-1], low[::-1], strict=True)
                            ]
                        )
                    )
                py = screen(y)
                pen = QPen(color, 1.8)
                if line.dashed:
                    pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.setBrush(color)
                edges = np.flatnonzero(
                    np.diff(np.isfinite(y), prepend=False, append=False)
                )
                for a, b in edges.reshape(-1, 2):
                    jumps = (
                        np.flatnonzero(abs(np.diff(y[a:b])) > 180) + a + 1
                        if name == i18n.text("Phase °")
                        else []
                    )
                    for stop in [*jumps, b]:
                        points = QPolygonF(
                            [QPointF(px[k], py[k]) for k in range(a, stop)]
                        )
                        if stop - a > 1:
                            p.drawPolyline(points)
                        if stop - a < 30:
                            for point in points:
                                p.drawEllipse(point, 2.5, 2.5)
                        a = stop

"""Annotated, synchronised readout for guided stop traces."""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen
from PySide6.QtWidgets import QPushButton

from pid_tune import i18n

from .series import Curves


def number(value):
    return i18n.decimal(f"{value:.1f}".removesuffix(".0"))


class StopPlot(Curves):
    """Two finite series with a shared clock, anchored at the return to neutral."""

    def __init__(self):
        super().__init__()
        self.zoom = QPushButton(i18n.text("After neutral"))
        self.zoom.setCheckable(True)
        self.zoom.setToolTip(i18n.text("Zoom in on the trace from 0 ms onward"))
        self.zoom.toggled.connect(self.rescale)
        self.zoom.hide()
        self.setMouseTracking(True)
        self.cursor_index = None
        self.names = ()
        self.peak = None

    def display(self, lines, labels, unit, empty, bounds=None):
        self.cursor_index = None
        self.names = ()
        self.peak = None
        self.zoom.hide()
        self.zoom.setChecked(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip("")
        self.setAccessibleName("")
        self.setAccessibleDescription("")
        super().display(lines, labels, unit, empty, bounds)

    def stops(self, lines, names, peak=None):
        self.display(lines, ("°/s",), "ms", "")
        self.names = names
        self.peak = peak
        self.zoom.show()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip(
            i18n.text(
                "Hover over the plot or use the arrow keys to compare both rotation rates at the same time."
            )
        )
        self.setAccessibleName(
            i18n.text("Rotation speed · ") + i18n.text(" and ").join(names)
        )
        self.rescale()

    def rescale(self):
        if not self.names:
            return
        self.move_cursor(None)
        self.zoom.setText(
            i18n.text("Full view")
            if self.zoom.isChecked()
            else i18n.text("After neutral")
        )
        t = self.lines[0].x
        self.first = int(t.searchsorted(0)) if self.zoom.isChecked() else 0
        self.update()

    def readout(self):
        i = self.cursor_index
        if i is None:
            return ""
        values = [
            f"{name} {number(line.rows[0][i])}"
            for name, line in zip(self.names, self.lines, strict=True)
        ]
        return (
            (i18n.text("{0} ms ·   ").format(f"{number(self.lines[0].x[i])}"))
            + "   ·   ".join(values)
            + " °/s"
        )

    def move_cursor(self, index):
        self.cursor_index = index
        self.setAccessibleDescription(self.readout())
        self.update()

    def mouseMoveEvent(self, event):
        if self.names:
            t = self.lines[0].x
            left, width = self.x_geometry()
            fraction = np.clip((event.position().x() - left) / width, 0, 1)
            time = t[self.first] + fraction * (t[-1] - t[self.first])
            self.move_cursor(int(np.argmin(abs(t - time))))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self.names:
            self.move_cursor(None)
        super().leaveEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if self.names and key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Escape):
            if key == Qt.Key.Key_Escape:
                self.move_cursor(None)
                return
            t = self.lines[0].x
            i = self.cursor_index
            if i is None:
                i = int(t.searchsorted(0))
            else:
                i += 1 if key == Qt.Key.Key_Right else -1
            self.move_cursor(max(self.first, min(len(t) - 1, i)))
            return
        super().keyPressEvent(event)

    def x_geometry(self):
        if not self.names:
            return super().x_geometry()
        return 54, max(1, self.width() - 77)

    def draw(self, p):
        if not self.names:
            return super().draw(p)
        left, width = self.x_geometry()
        top, bottom = 32, self.height() - 30
        t = self.lines[0].x[self.first :]
        data = [line.rows[0][self.first :] for line in self.lines]
        lo = min(0, min(float(y.min()) for y in data))
        hi = max(0, max(float(y.max()) for y in data))
        margin = max(1, (hi - lo) * 0.08)
        lo -= margin
        hi += margin

        def x(ms):
            return left + width * (ms - t[0]) / max(t[-1] - t[0], 1e-6)

        def y(speed):
            return top + (bottom - top) * (hi - speed) / (hi - lo)

        def label(rect, text, color="#bfcee2", align=Qt.AlignmentFlag.AlignCenter):
            p.setPen(QColor(color))
            p.drawText(rect, align, text)

        font = p.font()
        font.setPixelSize(12)
        p.setFont(font)
        p.fillRect(self.rect(), QColor("#131c29"))
        if self.hasFocus():
            p.setPen(QColor("#77afff"))
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        p.fillRect(
            QRectF(x(0), top, x(min(60, t[-1])) - x(0), bottom - top),
            QColor(255, 181, 103, 16),
        )
        for speed in (
            np.linspace(lo + margin, hi - margin, 5) if hi - lo > 2 * margin else [0]
        ):
            if abs(y(speed) - y(0)) < 15:
                continue
            p.setPen(QColor("#2a394d"))
            p.drawLine(QPointF(left, y(speed)), QPointF(left + width, y(speed)))
            label(
                QRectF(0, y(speed) - 10, left - 7, 20),
                number(speed),
                align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )
        p.setPen(QColor("#718299"))
        p.drawLine(QPointF(left, y(0)), QPointF(left + width, y(0)))
        label(
            QRectF(0, y(0) - 10, left - 7, 20),
            "0",
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        step = next(
            (
                v
                for v in (10, 20, 25, 50, 100, 150, 200, 250, 500)
                if v * width >= 60 * (t[-1] - t[0])
            ),
            500,
        )
        for ms in range(int(np.ceil(t[0] / step)) * step, int(t[-1]) + 1, step):
            p.setPen(
                QPen(QColor("#aabbd2"), 1, Qt.PenStyle.DashLine)
                if ms == 0
                else QPen(QColor("#2a394d"))
            )
            p.drawLine(QPointF(x(ms), top), QPointF(x(ms), bottom))
            label(QRectF(x(ms) - 22, bottom + 4, 44, 21), str(ms))
        for line, values in zip(self.lines, data, strict=True):
            path = QPainterPath()
            path.moveTo(x(t[0]), y(values[0]))
            for px, py in zip(x(t[1:]), y(values[1:]), strict=True):
                path.lineTo(px, py)
            pen = QPen(QColor(line.color), 2.3)
            if line.dashed:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawPath(path)
        if self.cursor_index is not None:
            i = self.cursor_index
            px = x(self.lines[0].x[i])
            p.setPen(QColor("#dbeaff"))
            p.drawLine(QPointF(px, top), QPointF(px, bottom))
            for line in self.lines:
                p.setBrush(QColor(line.color))
                p.drawEllipse(QPointF(px, y(line.rows[0][i])), 4, 4)
            label(QRectF(0, 0, self.width(), 26), self.readout())
        else:
            label(QRectF(0, 0, 54, 24), "°/s")
            # Reserve the upper margin for labels so no annotation hides a sample.
            right = left + width
            if self.peak is not None:
                ms, speed, text = self.peak
                point = QPointF(x(ms), y(speed))
                color = self.lines[0].color
                p.setPen(QPen(QColor(color), 2))
                p.setBrush(QColor("#131c29"))
                p.drawEllipse(point, 5, 5)
                length = p.fontMetrics().horizontalAdvance(text) + 12
                right -= length
                label(QRectF(right, 0, length, 24), text, color)
            label(
                QRectF(max(left, min(x(0) - 57, right - 115)), 0, 115, 24),
                i18n.text("Return to neutral"),
            )

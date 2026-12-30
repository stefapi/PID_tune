"""Shared horizontal navigation and native cursor readout for Qt traces."""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QWidget

from pid_tune import i18n

from ..analysis.explorer import Traces
from .views import Track, tracks


class Plot(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumHeight(155)
        self.setToolTip(
            i18n.text(
                "Zoom wheel · Slide to frame · Right click to move · Two clicks to mark A and B"
            )
        )
        self.traces: Traces | None = None
        self.start = 0
        self.end = 1
        self.pins: list[int] = []
        self.hover: int | None = None
        self.drag: float | None = None
        self.pan: tuple[float, int] | None = None
        self.background: QPixmap | None = None

    def display(self, traces: Traces, reset: bool, layout: list[Track] | None = None):
        self.styles = {t.name: t for t in (layout or tracks(list(traces.channels)))}
        self.traces = traces
        self.hover = None
        self.drag = self.pan = None
        if reset:
            self.reset()
        else:
            self.set_range(self.start, self.end)

    def reset(self):
        if self.traces:
            self.pins.clear()
            x = self.traces.x
            self.set_range(int(x[0]), int(x[-1]) + 1)

    def set_range(self, start: int, end: int):
        data = self.traces
        if not data:
            return
        lo, hi = int(data.x[0]), int(data.x[-1]) + 1
        span = max(1, min(hi - lo, end - start))
        start = max(lo, min(hi - span, start))
        first, stop = data.interval(start, start + span)
        if first == stop:
            return
        self.start, self.end = start, start + span
        self.hover = None
        self.background = None
        self.update()
        self.changed.emit()

    def sample(self, px: float) -> int:
        assert self.traces
        a, b = self.traces.interval(self.start, self.end)
        return min(b - 1, max(a, self.traces.closest(self.position(px))))

    def position(self, px: float) -> float:
        return self.start + max(0, min(1, (px - 65) / (self.width() - 80))) * (
            self.end - self.start - 1
        )

    def map_x(self, x):
        return 65 + (x - self.start) * (self.width() - 80) / max(
            1, self.end - self.start - 1
        )

    def wheelEvent(self, event):
        if not self.traces:
            return
        pos = self.position(event.position().x())
        factor = 0.65 if event.angleDelta().y() > 0 else 1 / 0.65
        self.set_range(
            round(pos - (pos - self.start) * factor),
            round(pos + (self.end - pos) * factor),
        )

    def mousePressEvent(self, event):
        if not self.traces:
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.pan = (event.position().x(), self.start)
        elif event.button() == Qt.MouseButton.LeftButton:
            self.drag = event.position().x()

    def mouseMoveEvent(self, event):
        if not self.traces:
            return
        px = event.position().x()
        if self.pan:
            span = self.end - self.start
            start = self.pan[1] + round((self.pan[0] - px) * span / (self.width() - 80))
            self.set_range(start, start + span)
        else:
            self.hover = self.sample(px)
            self.update()

    def mouseReleaseEvent(self, event):
        self.pan = None
        if self.drag is None or not self.traces:
            return
        start = self.drag
        self.drag = None
        px = event.position().x()
        if abs(start - px) > 4:
            a, b = sorted((self.position(start), self.position(px)))
            self.set_range(round(a), round(b) + 1)
        else:
            if len(self.pins) == 2:
                self.pins.clear()
            self.pins.append(self.sample(px))
            self.changed.emit()
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def resizeEvent(self, event):
        self.background = None

    def draw_curves(self, data: Traces):
        w, h = self.width(), self.height()
        layer = QPixmap(self.size() * self.devicePixelRatioF())
        layer.setDevicePixelRatio(self.devicePixelRatioF())
        layer.fill(QColor("#121d30"))
        painter = QPainter(layer)
        font = painter.font()
        font.setPixelSize(11)
        painter.setFont(font)
        left, right = data.interval(self.start, self.end)
        dense = right - left > 2 * (w - 80)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, not dense)
        groups: dict[tuple[str, str, float | None, float | None], list[str]] = {}
        for name, c in data.channels.items():
            t = self.styles[name]
            groups.setdefault(
                (c.unit, name if t.separate else "", t.low, t.high), []
            ).append(name)
        self.per_row = max(1, (w - 112) // 150)
        self.header = 30 + 17 * ((max(1, len(data.channels)) - 1) // self.per_row)
        for i in range(6):
            px = 65 + (w - 80) * i / 5
            painter.setPen(QColor("#26354b"))
            painter.drawLine(int(px), self.header, int(px), h - 24)
            painter.setPen(QColor("#a3b4ce"))
            value = self.position(px)
            tick = (
                f"{(value - int(data.x[0])) / 1e6:.4f}"
                if data.by_time
                else str(round(value))
            )
            painter.drawText(min(int(px) - 24, w - 66), h - 6, tick)
        painter.drawText(6, h - 6, "s" if data.by_time else i18n.text("frame"))
        if not groups:
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                i18n.text("No signal available in this view"),
            )
        for group, ((unit, _, low, high), names) in enumerate(groups.items()):
            height = (h - 28 - self.header) / len(groups)
            top = self.header + 1 + group * height
            bounds: list[float] = []
            for name in names:
                v = data.values[name][left:right]
                if np.isfinite(v).any():
                    bounds.extend((float(np.nanmin(v)), float(np.nanmax(v))))
            lo, hi = (min(bounds), max(bounds)) if bounds else (-1, 1)
            if low is not None and high is not None:
                lo, hi = low, high
            if lo == hi:
                lo -= 1
                hi += 1
            painter.setPen(QColor("#98abc6"))
            painter.drawText(5, int(top) + 12, f"{hi:.4g}")
            painter.drawText(5, int(top + height / 2) + 4, unit)
            painter.drawText(5, int(top + height) - 4, f"{lo:.4g}")
            for j in range(3):
                y = int(top + height * j / 2)
                painter.setPen(QColor("#31415b"))
                painter.drawLine(65, y, w - 15, y)
            painter.save()
            painter.setClipRect(QRectF(65, top, w - 80, height))
            for name in names:
                color = self.styles[name].color
                painter.setPen(QPen(QColor(color), 1 if dense else 1.25))
                for indices in data.paths(name, self.start, self.end, w - 80):
                    xs = self.map_x(data.x[indices])
                    ys = (
                        top
                        + 4
                        + (hi - data.values[name][indices]) * (height - 8) / (hi - lo)
                    )
                    if len(indices) == 1:
                        painter.drawPoint(QPointF(xs[0], ys[0]))
                    else:
                        painter.drawPolyline(
                            QPolygonF(
                                [QPointF(x, y) for x, y in zip(xs, ys, strict=True)]
                            )
                        )
            painter.restore()
        painter.end()
        self.background = layer

    def paintEvent(self, event):
        data = self.traces
        if not data or self.width() <= 80:
            return
        if self.background is None:
            self.draw_curves(data)
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.background)
        font = painter.font()
        font.setPixelSize(12)
        painter.setFont(font)
        if self.drag is not None and self.hover is not None:
            px = self.map_x(data.x[self.hover])
            painter.fillRect(
                QRectF(
                    min(px, self.drag),
                    self.header,
                    abs(px - self.drag),
                    self.height() - self.header - 25,
                ),
                QColor(90, 180, 255, 48),
            )
        for letter, i in zip("AB", self.pins):
            if self.start <= data.x[i] < self.end:
                x = int(self.map_x(data.x[i]))
                painter.setPen(QColor("#ffcc88"))
                painter.drawLine(x, self.header, x, self.height() - 22)
                painter.drawText(x + 3, self.header + 14, letter)
        idx = self.hover
        if idx is not None:
            x = int(self.map_x(data.x[idx]))
            painter.setPen(QColor("#dce8f8"))
            painter.drawLine(x, self.header, x, self.height() - 22)
        painter.setPen(QColor("#eaf3ff"))
        painter.drawText(
            7,
            19,
            f"{(int(data.time[idx]) - int(data.time[0])) / 1e6:.6f} s"
            if idx is not None and data.by_time
            else (i18n.text("Frame {0}").format(f"{idx}"))
            if idx is not None
            else i18n.text("Relative time")
            if data.by_time
            else i18n.text("Frame"),
        )
        step = (self.width() - 112) // min(self.per_row, max(1, len(data.channels)))
        for i, (name, values) in enumerate(data.values.items()):
            value = ""
            if idx is not None:
                value = f" {values[idx]:.4g}" if np.isfinite(values[idx]) else " —"
            text = name + value
            painter.setPen(QColor(self.styles[name].color))
            pos = 112 + step * (i % self.per_row)
            painter.drawText(
                pos,
                19 + 17 * (i // self.per_row),
                painter.fontMetrics().elidedText(
                    text, Qt.TextElideMode.ElideMiddle, step - 6
                ),
            )
        painter.end()

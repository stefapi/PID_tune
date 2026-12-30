"""Inspect the spectrum of one Explorer channel and recover native windows."""

import re
import sqlite3
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QRect, Qt, QThread, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..analysis.explorer import HELD, Traces, catalogue, sensitive
from ..analysis.filtering import compare, gyro_channels
from ..analysis.navigation import Selection
from ..analysis.noise import Noise, analyze
from ..analysis.regimes import channels, conditions
from ..storage.profiles import session_poles
from .chain import ChainDialog
from .filtering import FilterDialog
from .regimes import RegimeDialog
from .response import label
from .series import Curves, Series
from .spectral_colors import FLOOR, db, spectral_palette


class NoiseThread(QThread):
    def __init__(self, ex, name) -> None:
        super().__init__()
        self.session = ex.session
        self.view = ex.rpm_session
        self.cache = ex.cache
        self.name = name
        self.reference = ex.reference()
        self.result: Noise | None = None
        self.error = ""
        self.pair = None

    def run(self):
        try:
            keys = gyro_channels(self.name, self.session)
            data = Traces(
                self.cache / self.session["arrow"],
                self.view,
                [self.name, *keys, *channels(self.session)],
            )
            selection = Selection.decode(self.reference, data)
            self.bounds = (selection.start, selection.end)
            self.unit = data.channels[self.name].unit.replace("deg", "°")
            result = analyze(
                data,
                self.name,
                *data.interval(*self.bounds),
                self.isInterruptionRequested,
            )
            self.conditions = conditions(
                result, self.session, data.values, self.isInterruptionRequested
            )
            if keys and len(result.starts):
                self.pair = compare(
                    result,
                    data.values[keys[0]],
                    data.values[keys[1]],
                    self.isInterruptionRequested,
                )
            self.result = result
        except InterruptedError:
            self.error = i18n.text("Analysis canceled")
        except (ValueError, KeyError, OSError) as exc:
            self.error = str(exc)


class Heatmap(QWidget):
    selected = Signal(int, int, int, int)

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(165)
        self.data: Noise | None = None
        self.row = self.column = 0
        self.image = QImage()

    def display(self, data, bounds):
        self.data = data
        self.bounds = bounds
        self.image = QImage()
        if data is not None:
            self.high = max(
                -110, float(np.ceil(db(np.percentile(data.psd, 99.9)) / 10) * 10)
            )
            self.low = max(FLOOR, self.high - 90)
            levels = (db(data.psd) - self.low) / (self.high - self.low)
            self.levels = np.clip(255 * levels, 0, 255).astype(np.uint8)
        else:
            self.levels = None
        self.update()

    def area(self):
        return QRect(67, 12, max(1, self.width() - 159), max(1, self.height() - 46))

    def raster(self, w, h):
        # Reduce every occupied pixel by maximum, including peaks narrower than a pixel.
        data = self.data
        start, end = self.bounds
        centers = data.centers_us
        edges = np.linspace(start, end, w + 1)
        self.time_edges = centers.searchsorted(edges)
        self.freq_edges = np.rint(np.linspace(0, len(data.frequency), h + 1)).astype(
            int
        )
        times = (edges[:-1] + edges[1:]) / 2
        right = np.minimum(centers.searchsorted(times), len(centers) - 1)
        left = np.maximum(right - 1, 0)
        nearest = np.where(
            abs(times - centers[left]) < abs(times - centers[right]), left, right
        )
        self.rows = np.where(
            abs(times - centers[nearest]) <= data.size * 1e6 / (4 * data.rate),
            nearest,
            -1,
        )
        self.bins = np.rint(np.linspace(0, len(data.frequency) - 1, h)).astype(int)
        occupied = np.flatnonzero(np.diff(self.time_edges))
        levels = self.levels[self.rows]
        levels[occupied] = np.maximum.reduceat(
            self.levels, self.time_edges[occupied], axis=0
        )
        self.rows[occupied] = self.time_edges[occupied]
        columns = np.flatnonzero(np.diff(self.freq_edges))
        reduced = levels[:, self.bins]
        reduced[:, columns] = np.maximum.reduceat(
            levels, self.freq_edges[columns], axis=1
        )
        return np.ascontiguousarray(
            np.where(
                self.rows < 0, 0, 1 + reduced[:, ::-1].T.astype(float) * 254 / 255
            ),
            dtype=np.uint8,
        )

    def contributors(self, x, y):
        if self.rows[x] < 0:
            return None
        a, b = self.time_edges[x : x + 2]
        c, d = self.freq_edges[y : y + 2]
        if a == b:
            a, b = self.rows[x], self.rows[x] + 1
        if c == d:
            c, d = self.bins[y], self.bins[y] + 1
        return a, b, c, d

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor("#121d30"))
            data = self.data
            if data is None:
                return
            area = self.area()
            w, h = area.width(), area.height()
            start, end = self.bounds
            if self.image.size() != area.size():
                pixels = self.raster(w, h)
                img = QImage(pixels.data, w, h, w, QImage.Format.Format_Indexed8)
                palette = spectral_palette()
                img.setColorTable(palette)
                self.image = img.copy()
                self.palette_colors = palette
            p.drawImage(area, self.image)
            for i in range(h):
                p.setPen(
                    QColor.fromRgb(self.palette_colors[255 - int(i * 254 / (h - 1))])
                )
                p.drawLine(
                    area.right() + 10, area.top() + i, area.right() + 20, area.top() + i
                )
            p.setPen(QColor("#c1cee1"))
            for k in range(5):
                frac = k / 4
                y = int(area.bottom() - frac * (h - 12))
                p.drawText(4, y, f"{frac * data.rate / 2:.0f} Hz")
                p.drawText(
                    area.right() + 25,
                    y,
                    f"{self.low + frac * (self.high - self.low):.1f}",
                )
                p.drawText(
                    int(area.left() + w * frac) - 25,
                    area.bottom() + 23,
                    f"{(start + (end - start) * frac) / 1e6:.2f} s",
                )
            p.drawText(area.right() + 55, area.bottom() + 23, "dB")
            x = int(
                area.left() + w * (data.centers_us[self.row] - start) / (end - start)
            )
            y = int(area.bottom() - (h - 1) * self.column / (len(data.frequency) - 1))
            p.setPen(QPen(QColor("#ffffff"), 1, Qt.PenStyle.DashLine))
            p.drawLine(x, area.top(), x, area.bottom())
            p.drawLine(area.left(), y, area.right(), y)

    def mousePressEvent(self, event):
        area = self.area()
        pos = event.position().toPoint()
        if self.data and area.contains(pos):
            if self.image.size() != area.size():
                return
            cell = self.contributors(pos.x() - area.left(), area.bottom() - pos.y())
            if cell:
                a, b, c, d = cell
                block = self.data.psd[a:b, c:d]
                row, column = np.unravel_index(block.argmax(), block.shape)
                self.selected.emit(
                    int(a + row), int(c + column), int(b - a), int(d - c)
                )
                self.setToolTip(
                    i18n.text("{0} windows × {1} lines · maximum displayed").format(
                        f"{b - a}", f"{d - c}"
                    )
                )


class NoisePanel(QWidget):
    finished = Signal()
    open_explorer = Signal()

    def __init__(self, ex) -> None:
        super().__init__()
        self.ex = ex
        self.worker: NoiseThread | None = None
        self.result: Noise | None = None
        layout = QVBoxLayout(self)
        self.preview = label()
        self.preview.setObjectName("eyebrow")
        layout.addWidget(self.preview)
        top = QHBoxLayout()
        self.signal = QComboBox()
        top.addWidget(self.signal, 1)
        self.chain_button = QPushButton(i18n.text("Filter chain..."))
        self.chain_button.clicked.connect(self.open_chain)
        top.addWidget(self.chain_button)
        self.compare_button = QPushButton(i18n.text("Gyro before / after..."))
        self.compare_button.clicked.connect(self.open_pair)
        top.addWidget(self.compare_button)
        self.run_button = QPushButton(i18n.text("Analyze this range"))
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(self.start)
        top.addWidget(self.run_button)
        layout.addLayout(top)
        self.summary = label()
        layout.addWidget(self.summary)
        self.tabs = QTabWidget()
        self.map = Heatmap()
        self.psd = Curves()
        self.fft = Curves()
        self.tabs.addTab(self.map, i18n.text("Spectrogram"))
        self.tabs.addTab(self.psd, i18n.text("Average density"))
        self.tabs.addTab(self.fft, i18n.text("Average FFT amplitude"))
        layout.addWidget(self.tabs, 1)
        self.legend = label()
        layout.addWidget(self.legend)
        controls = QHBoxLayout()
        self.window_box = QSpinBox()
        self.window_box.setMinimum(1)
        self.window_box.setPrefix(i18n.text("Window "))
        controls.addWidget(self.window_box)
        self.bin = QSpinBox()
        self.bin.setPrefix(i18n.text("Frequency bin "))
        controls.addWidget(self.bin)
        controls.addWidget(QLabel(i18n.text("Band")))
        self.low, self.high = QSpinBox(), QSpinBox()
        for box, v in ((self.low, 20), (self.high, 90)):
            box.setRange(0, 50000)
            box.setSuffix(" Hz")
            box.setValue(v)
            controls.addWidget(box)
            box.valueChanged.connect(self.update_band)
        layout.addLayout(controls)
        self.readout = label()
        layout.addWidget(self.readout)
        row = QHBoxLayout()
        self.regimes = QPushButton(i18n.text("Throttle, RPM and peaks…"))
        self.regimes.clicked.connect(self.open_regimes)
        row.addWidget(self.regimes)
        self.strong = QPushButton(i18n.text("Maximum band"))
        self.strong.clicked.connect(self.maximum)
        row.addWidget(self.strong)
        self.jump = QPushButton(i18n.text("Open window in Curves"))
        self.jump.clicked.connect(self.navigate)
        row.addWidget(self.jump)
        layout.addLayout(row)
        self.signal.currentIndexChanged.connect(self.clear)
        self.map.selected.connect(self.choose_cell)
        self.window_box.valueChanged.connect(self.describe)
        self.bin.valueChanged.connect(self.describe)
        self.tabs.currentChanged.connect(self.describe)
        ex.plot.changed.connect(self.preview_range)
        self.bind()

    def bind(self):
        self.chain_button.setEnabled(bool(self.ex.session))
        self.local_poles = None
        if self.worker:
            self.worker.requestInterruption()
        self.signal.clear()
        if self.ex.session:
            channels = catalogue(self.ex.rpm_session)
            preferred = {
                "gyroADC": i18n.text("Filtered Gyro"),
                "gyroUnfilt": i18n.text("Gyro before filtering"),
                "axisD": i18n.text("Term D"),
            }
            for key, title in preferred.items():
                for i, axis in enumerate(
                    (
                        i18n.text("Roll"),
                        i18n.text("Pitch"),
                        i18n.text("Yaw"),
                    )
                ):
                    name = f"{key}[{i}]"
                    if name in channels:
                        self.signal.addItem(f"{axis} · {title} · {name}", name)
            for name in sorted(channels):
                if (
                    name not in HELD
                    and name not in ("time", "loopIteration")
                    and not sensitive(name)
                    and self.signal.findData(name) < 0
                ):
                    self.signal.addItem(name, name)
        self.clear()
        if self.isVisible():
            self.prepare()

    def showEvent(self, event):
        self.prepare()

    def prepare(self):
        if self.ex.pending:
            self.ex.refresh()
        self.preview_range()

    def preview_range(self):
        plot = self.ex.plot
        self.run_button.setEnabled(
            bool(plot.traces and self.signal.count() and not self.worker)
        )
        self.preview.setText(
            (
                i18n.text("PLOT RANGE · {0} to {1} s").format(
                    f"{plot.start / 1000000.0:.6f}", f"{plot.end / 1000000.0:.6f}"
                )
            )
            if plot.traces and plot.traces.by_time
            else i18n.text("Clock not available")
        )

    def clear(self):
        self.result = None
        self.pair = None
        self.compare_button.setEnabled(False)
        self.compare_button.setToolTip(
            i18n.text("Analyze a gyro with both signals in °/s.")
        )
        self.regimes.setEnabled(False)
        self.conditions = None
        self.power = None
        self.map.display(None, None)
        for plot in (self.fft, self.psd):
            plot.display([], (), "", i18n.text("Run an analysis"))
        self.legend.clear()
        self.readout.clear()
        self.summary.setText(
            i18n.text(
                "All selected modes, including CHIRP. Windows never cross segment boundaries or data gaps."
            )
        )
        for item in (self.jump, self.strong, self.window_box, self.bin):
            item.setEnabled(False)

    def start(self):
        if self.worker or not self.ex.reference():
            return
        self.clear()
        self.signal.setEnabled(False)
        self.run_button.setEnabled(False)
        self.summary.setText(i18n.text("Calculating the spectra..."))
        self.worker = NoiseThread(self.ex, self.signal.currentData())
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def complete(self):
        job = self.worker
        assert job is not None
        self.worker = None
        job.deleteLater()
        self.signal.setEnabled(True)
        self.preview_range()
        if (
            self.ex.session is job.session
            and self.signal.currentData() == job.name
            and (not job.name.startswith("motorHz[") or job.view is self.ex.rpm_session)
        ):
            if job.result is None:
                self.summary.setText(job.error)
            else:
                self.conditions = job.conditions
                self.display(job.result, job.bounds, job.unit)
                self.regimes.setEnabled(self.result is not None)
                if self.result:
                    self.pair = job.pair
                    if self.pair and len(self.pair.rows):
                        self.compare_button.setEnabled(True)
                        self.compare_button.setToolTip(
                            i18n.text("Compare gyros on common windows")
                        )
                    elif job.name.startswith(("gyroADC[", "gyroUnfilt[")):
                        self.summary.setText(
                            self.summary.text()
                            + (
                                i18n.text(" · No valid common window")
                                if self.pair
                                else i18n.text(
                                    " · Pair gyro before/after absent or unknown units"
                                )
                            )
                        )
        self.finished.emit()

    def show_acro(self, spec, low, high):
        self.clear()
        self.signal.setCurrentIndex(self.signal.findData(spec.source))
        self.low.setValue(low)
        self.high.setValue(high)
        self.conditions = spec.conditions
        self.pair = spec.pair
        s = self.ex.session
        self.display(
            spec.windows,
            (s["first_us"], s["last_us"] + 1),
            "°/s",
            scope=i18n.text("Free Acro"),
        )
        self.regimes.setEnabled(True)
        self.compare_button.setEnabled(bool(self.pair and len(self.pair.rows)))
        if self.compare_button.isEnabled():
            self.compare_button.setToolTip(i18n.text("Compare gyros on common windows"))

    def display(self, n, bounds, unit, scope=None):
        if scope is None:
            scope = i18n.text("All modes")
        self.unit = unit
        self.bounds = bounds
        summary = i18n.text(
            "{0} · {1}–{2} s · {3} Hz · Nyquist {4} Hz · Δf {5} Hz\nHann {6} Frames · 50% overlap · {7} windows · windows rejected for timing errors {8}, data {9}"
        ).format(
            f"{scope}",
            f"{bounds[0] / 1000000.0:.3f}",
            f"{bounds[1] / 1000000.0:.3f}",
            f"{n.rate:.2f}",
            f"{n.rate / 2:.2f}",
            f"{n.resolution:.3f}",
            f"{n.size}",
            f"{len(n.starts)}",
            f"{n.rejected_clock}",
            f"{n.rejected_missing}",
        )
        self.summary.setText(summary)
        if not len(n.starts):
            self.summary.setText(
                summary + i18n.text(" · No full window. Expand the range.")
            )
            return
        self.map.display(n, bounds)
        self.mean = n.psd.mean(axis=0)
        self.psd.display([Series(n.frequency, (db(self.mean),))], ("PSD dB",), "Hz", "")
        self.fft.display(
            [Series(n.frequency, (n.amplitude,))], (i18n.text("Amplitude"),), "Hz", ""
        )
        self.window_box.setMaximum(len(n.starts))
        self.bin.setMaximum(len(n.frequency) - 1)
        self.window_box.setEnabled(True)
        self.bin.setEnabled(True)
        self.result = n
        self.update_band()
        if self.power is not None:
            self.maximum()
        else:
            self.select(0, int(self.mean.argmax()))

    def update_band(self):
        if not self.result:
            return
        try:
            self.power = self.result.band(self.low.value(), self.high.value())
            self.warning = ""
        except ValueError as exc:
            self.power = None
            self.warning = str(exc)
        self.strong.setEnabled(self.power is not None)
        self.jump.setEnabled(self.power is not None)
        self.describe()

    def maximum(self):
        n = self.result
        if n and self.power is not None:
            row = int(self.power.argmax())
            bins = np.flatnonzero(
                (n.frequency >= self.low.value()) & (n.frequency <= self.high.value())
            )
            self.select(row, int(bins[n.psd[row, bins].argmax()]))

    def choose_cell(self, row, column, windows, bins):
        self.select(row, column)
        self.legend.setText(
            i18n.text(
                "dB ref. 1 ({0})²/Hz · selected pixel · {1} windows × {2} lines · maximum displayed"
            ).format(f"{self.unit}", f"{windows}", f"{bins}")
        )

    def select(self, row, column):
        self.window_box.setValue(row + 1)
        self.bin.setValue(column)
        self.describe()

    def describe(self):
        n = self.result
        if not n:
            return
        i, j = self.window_box.value() - 1, self.bin.value()
        self.map.row, self.map.column = i, j
        self.map.update()
        u = f"({self.unit})²"
        self.legend.setText(
            [
                (
                    i18n.text(
                        "dB ref. 1 {0}/Hz · grey without window · bounded colors · click on maximum per pixel"
                    ).format(f"{u}")
                ),
                (
                    i18n.text(
                        "dB ref. 1 {0}/Hz · linear mean before conversion · floor {1} dB"
                    ).format(f"{u}", f"{FLOOR}")
                ),
                (
                    i18n.text(
                        "Amplitude peak in {0} · average modules corrected for Hann gain"
                    ).format(f"{self.unit}")
                ),
            ][self.tabs.currentIndex()]
        )
        energy = self.warning or (
            i18n.text("Local power {0} {1} · RMS {2} {3}").format(
                f"{self.power[i]:.5g}",
                f"{u}",
                f"{np.sqrt(self.power[i]):.5g}",
                f"{self.unit}",
            )
        )
        self.readout.setText(
            i18n.text(
                "{0} s · Frames {1}–{2} · {3} Hz · Local PSD {4} {5}/Hz\n{6} · Mean PSD {7} {8}/Hz · amplitude {9} {10}"
            ).format(
                f"{n.centers_us[i] / 1000000.0:.6f}",
                f"{n.starts[i]}",
                f"{n.starts[i] + n.size - 1}",
                f"{n.frequency[j]:.3f}",
                f"{n.psd[i, j]:.5g}",
                f"{u}",
                f"{energy}",
                f"{self.mean[j]:.5g}",
                f"{u}",
                f"{n.amplitude[j]:.5g}",
                f"{self.unit}",
            )
        )

    def open_chain(self):
        dialog = ChainDialog(self, self.ex.session, self.ex)
        dialog.exec()
        dialog.deleteLater()

    def open_pair(self):
        n = self.result
        if not n or not self.pair or not len(self.pair.rows):
            return
        axis = int(self.signal.currentData()[-2])
        dialog = FilterDialog(self, n, self.pair, self.ex.session, axis, self.bounds)
        if dialog.exec() and self.result is n and dialog.target:
            self.select(*dialog.target)
            self.show_window(())
        dialog.deleteLater()

    def refresh_rpm(self):
        self.local_poles = None
        view = self.ex.rpm_session
        self.signal.blockSignals(True)
        current = self.signal.currentData()
        for i in reversed(range(self.signal.count())):
            if self.signal.itemData(i).startswith("motorHz["):
                self.signal.removeItem(i)
        for k in sorted(catalogue(view)):
            if k.startswith("motorHz["):
                self.signal.addItem(k, k)
        if current and current.startswith("motorHz["):
            self.signal.setCurrentIndex(max(0, self.signal.findData(current)))
            if self.worker:
                self.worker.requestInterruption()
            self.clear()
            self.summary.setText(
                i18n.text("Modified poles · restart the motor speed spectrum.")
            )
        self.signal.blockSignals(False)

    def open_regimes(self):
        n = self.result
        if not n or not self.conditions:
            return
        try:
            poles, origin = session_poles(self.ex.cache, self.ex.session)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.summary.setText(
                i18n.text("Local poles not available · {0}").format(f"{exc}")
            )
            return
        source = self.conditions
        if origin in ("correction", i18n.text("Profile confirmed")):
            source = replace(source, poles=poles)
        dialog = RegimeDialog(
            self,
            n,
            source,
            f"{self.signal.currentText()} · {self.bounds[0] / 1e6:.2f}–{self.bounds[1] / 1e6:.2f} s",
            self.unit,
            self.local_poles,
            origin=origin,
        )
        accepted = dialog.exec()
        if self.result is n:
            self.local_poles = dialog.local_poles()
            if accepted and dialog.target:
                row, column, extras = dialog.target
                self.select(row, column)
                self.show_window(extras)
        dialog.deleteLater()

    def navigate(self):
        self.show_window(())

    def show_window(self, extras):
        n = self.result
        data = self.ex.plot.traces
        if n and data:
            first = int(n.starts[self.window_box.value() - 1])
            name = self.signal.currentData()
            band = f"bandPower({self.low.value()},{self.high.value()}):{name}"
            match = re.fullmatch(r"(gyroADC|gyroUnfilt|axisD)\[([012])\]", name)
            axis = int(match[2]) if match else self.ex.axis.currentIndex()
            names = (
                [
                    f"{k}[{axis}]"
                    for k in ("gyroUnfilt", "gyroADC", "axisD")
                    if f"{k}[{axis}]" in self.ex.session["fields"]
                ]
                if match
                else [name]
            )
            if self.power is not None:
                names.append(band)
            names.extend(key for key in extras if key not in names)
            ref = Selection(
                int(data.time[first]),
                int(data.time[first + n.size - 1]) + 1,
                (first + n.size // 2,),
                axis,
                i18n.text("Filtering"),
                tuple(names),
            ).encode(data)
            self.open_explorer.emit()
            self.ex.restore(ref)

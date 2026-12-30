"""Inspect a frozen spectrum and its experimental step reconstruction."""

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTableWidgetSelectionRange,
    QTabWidget,
    QVBoxLayout,
)

from pid_tune import i18n

from ..analysis.bode import free_bode
from ..analysis.response import MIN_BAND_HZ, MIN_WINDOWS, Response, Spectrum
from ..analysis.tracking import Tracking
from .bode import BodeView
from .series import COLORS, Curves, Series

BLOCKERS = {
    "invalid_clock": i18n.text("Invalid clock or sample rate"),
    "missing_throttle": i18n.text("Mixer throttle unavailable"),
    "too_short": i18n.text("At least two frames are required"),
    "no_free_interval": i18n.text("No continuous interval in free Acro"),
    "filtered": i18n.text("No frame pairs match the filters"),
    "missing_samples": i18n.text("No valid measurement pairs"),
    "missing": i18n.text("Field absent"),
    "unknown_scale": i18n.text("Unqualified unit"),
}


def reason(code: str) -> str:
    key, _, name = code.partition(":")
    return " ".join((BLOCKERS.get(key, key), name)).strip()


REASONS = {
    "few_windows": (
        i18n.text("Insufficient duration · minimum {0} windows").format(
            f"{MIN_WINDOWS}"
        )
    ),
    "weak_input": i18n.text("Insufficient excitation"),
    "low_coherence": i18n.text("Coherence below 0.80"),
    "unstable": i18n.text("Fewer than three blocks agree"),
    "dc": i18n.text("DC gain not confirmed"),
    "bandwidth": (
        i18n.text(
            "Insufficient continuous bandwidth to estimate rise time and peak (minimum {0} Hz)"
        ).format(f"{MIN_BAND_HZ}")
    ),
    "dispersion": i18n.text("Response varies too much between blocks"),
    "plateau": i18n.text("Unknown plateau"),
    "regularization": i18n.text("Estimate too sensitive to regularization"),
    "threshold": i18n.text("Rise threshold not reached"),
}


def coverage(s: Spectrum) -> str:
    count = int(s.accepted.sum())
    if not count:
        return (
            i18n.text("Welch · no usable frequencies · first rejection at 0 Hz · ")
            + REASONS[s.reasons[0]]
        )
    gap = s.first_gap
    if gap is None:
        return i18n.text("Welch · all qualified frequencies up to {0} Hz").format(
            f"{s.frequency[-1]:.2f}"
        )
    if gap == 0:
        edge = i18n.text("DC component rejected")
    elif gap == 1:
        edge = i18n.text("only DC precedes the first gap")
    else:
        edge = i18n.text("continuous band from 0 to {0} Hz").format(
            f"{s.continuous_hz:.2f}"
        )
    return i18n.text("Partial Welch · {0} · first rejection at {1} Hz · {2}").format(
        f"{edge}", f"{s.frequency[gap]:.2f}", f"{REASONS[s.reasons[gap]]}"
    )


def plot_responses(transfer: Curves, step: Curves, responses: list[Response | None]):
    spectra, steps = [], []
    for color, r in zip(COLORS, responses):
        if not r:
            continue
        s = r.spectrum
        if s.accepted.any():
            end = min(len(s.frequency), int(np.flatnonzero(s.accepted)[-1]) + 2)
            spectra.append(
                Series(
                    s.frequency[:end],
                    (
                        abs(s.transfer[:end]),
                        np.angle(s.transfer[:end], deg=True),
                        s.coherence[:end],
                    ),
                    color,
                )
            )
        if r.step and r.curve is not None and r.blocks is not None:
            steps.append(
                Series(
                    np.arange(len(r.curve)) * 1000 / s.rate, (r.curve,), color, r.blocks
                )
            )
    message = i18n.text("See the rejection reasons below.")
    if len(responses) == 1:
        single = responses[0]
        message = (
            REASONS.get(
                single.refusal,
                i18n.text("No usable frequencies"),
            )
            if single
            else i18n.text("Tracking or sample rate unavailable")
        )
    missing = i18n.text("No qualified transfer")
    if len(responses) == 1 and responses[0]:
        missing = coverage(responses[0].spectrum)
    transfer.display(
        spectra,
        (i18n.text("Gain"), i18n.text("Phase °"), i18n.text("Coherence")),
        "Hz",
        missing,
    )
    step.display(steps, (i18n.text("Response"),), "ms", message)


def label():
    text = QLabel()
    text.setWordWrap(True)
    text.setTextFormat(Qt.TextFormat.PlainText)
    return text


class ResponseDialog(QDialog):
    def __init__(self, parent, result: Tracking):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Tracking in Free Acro · Welch and Wiener"))
        self.resize(965, 685)
        self.analysis = result
        self.target: tuple[int, int, int] | None = None
        layout = QVBoxLayout(self)
        self.axis = QComboBox()
        self.axis.addItems(
            [
                i18n.text("Roll"),
                i18n.text("Pitch"),
                i18n.text("Yaw"),
            ]
        )
        header = QHBoxLayout()
        header.addWidget(self.axis)
        self.direct = label()
        self.direct.setObjectName("eyebrow")
        header.addWidget(self.direct, 1)
        layout.addLayout(header)
        self.summary = label()
        self.summary.setToolTip(
            i18n.text(
                "Frequency qualification · coherence ≥ 0.80 and at least 3 blocks out of 4 with coherence ≥ 0.70 and complex deviation ≤ 15%."
            )
        )
        layout.addWidget(self.summary)
        self.coverage = label()
        layout.addWidget(self.coverage)
        self.regions = QComboBox()
        self.regions.setAccessibleName(
            i18n.text("Bands, isolated bins and rejection reasons")
        )
        row = QHBoxLayout()
        row.addWidget(self.regions, 1)
        self.inspect = QPushButton(i18n.text("See frequencies"))
        self.inspect.clicked.connect(self.inspect_region)
        row.addWidget(self.inspect)
        layout.addLayout(row)
        self.tabs = QTabWidget()
        self.transfer = Curves()
        self.step = Curves()
        self.tabs.addTab(self.transfer, i18n.text("Welch transfer function"))
        self.tabs.addTab(self.step, i18n.text("Reconstructed step response"))
        self.table = QTableWidget(0, 7)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setHorizontalHeaderLabels(
            [
                "Hz",
                i18n.text("Input PSD"),
                i18n.text("Gain"),
                i18n.text("Phase °"),
                i18n.text("Raw coherence"),
                i18n.text("Blocks"),
                i18n.text("Qualification"),
            ]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header_item = self.table.horizontalHeaderItem(4)
        assert header_item is not None
        header_item.setToolTip(
            i18n.text(
                "Raw coherence before validation. Undefined if either channel has zero power or fewer than two windows are available."
            )
        )
        self.tabs.addTab(self.table, i18n.text("Frequency"))
        self.bode = BodeView()
        self.tabs.addTab(self.bode, i18n.text("Bode · free flight"))
        layout.addWidget(self.tabs)
        self.info = label()
        layout.addWidget(self.info)
        row = QHBoxLayout()
        self.windows = QComboBox()
        row.addWidget(self.windows, 1)
        self.open_button = QPushButton(i18n.text("Open window in Curves"))
        self.open_button.clicked.connect(self.open_window)
        row.addWidget(self.open_button)
        layout.addLayout(row)
        self.axis.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def inspect_region(self):
        region = self.regions.currentData()
        if region is not None:
            self.tabs.setCurrentWidget(self.table)
            self.table.clearSelection()
            self.table.setCurrentCell(region.start, 0)
            self.table.setRangeSelected(
                QTableWidgetSelectionRange(
                    region.start, 0, region.stop - 1, self.table.columnCount() - 1
                ),
                True,
            )
            self.table.scrollToItem(
                self.table.item(region.start, 0),
                QAbstractItemView.ScrollHint.PositionAtTop,
            )

    def open_window(self):
        r = self.analysis.axes[self.axis.currentIndex()].response
        i = self.windows.currentIndex()
        if r and i >= 0:
            start = int(r.spectrum.starts[i])
            self.target = (self.axis.currentIndex(), start, start + r.spectrum.size)
            self.accept()

    def refresh(self):
        axis = self.analysis.axes[self.axis.currentIndex()]
        r = axis.response
        self.windows.clear()
        self.regions.clear()
        self.coverage.clear()
        self.inspect.setEnabled(bool(r))
        self.regions.setEnabled(bool(r))
        m = axis.metrics
        blockers = " · ".join(map(reason, axis.blockers))
        self.direct.setText(
            (
                i18n.text(
                    "Measured tracking · {0} s · RMS error {1} °/s · signed peak {2} °/s"
                ).format(
                    f"{m.duration_us / 1000000.0:.3f}",
                    f"{m.rms:.2f}",
                    f"{m.peak_error:+.2f}",
                )
            )
            if m
            else i18n.text("Tracking unavailable · ") + blockers
        )
        self.table.setRowCount(0)
        self.open_button.setEnabled(bool(r and len(r.spectrum.starts)))
        plot_responses(self.transfer, self.step, [r])
        self.bode.display(free_bode(r.spectrum) if r else None)
        if not r:
            self.summary.setText(
                i18n.text("Welch and Wiener not available · ")
                + (blockers or i18n.text("unknown rate"))
            )
            self.info.setText("")
            return
        s = r.spectrum
        self.coverage.setText(coverage(s))
        for region in s.regions:
            start, end = s.frequency[region.start], s.frequency[region.stop - 1]
            span = (
                f"{start:.3f}–{end:.3f} Hz"
                if end > start
                else (i18n.text("Bin at {0} Hz").format(f"{start:.3f}"))
            )
            status = REASONS[region.reason] if region.reason else i18n.text("Retained")
            self.regions.addItem(f"{span} · {status}", region)
        self.summary.setText(
            i18n.text(
                "{0} Hz · Hann {1} frames ({2} ms) · 50% overlap · Δf {3} Hz\n{4} windows · {5} s without double counting · {6} windows rejected for timing errors · {7} / {8} frequencies used · PSD in (°/s)²/Hz"
            ).format(
                f"{s.rate:.2f}",
                f"{s.size}",
                f"{1000 * s.size / s.rate:.1f}",
                f"{s.rate / s.size:.3f}",
                f"{len(s.starts)}",
                f"{s.covered_seconds:.3f}",
                f"{s.rejected_clock}",
                f"{s.accepted.sum()}",
                f"{len(s.frequency)}",
            )
        )
        self.windows.addItems(
            [
                (
                    i18n.text("Window {0} · frames {1} to {2}").format(
                        f"{i + 1}", f"{a}", f"{a + s.size - 1}"
                    )
                )
                for i, a in enumerate(s.starts)
            ]
        )
        self.table.setRowCount(len(s.frequency))
        for i, f in enumerate(s.frequency):
            vals = [
                f"{f:.3f}",
                f"{s.input_psd[i]:.4g}" if len(s.starts) else "—",
                "—",
                "—",
                f"{s.raw_coherence[i]:.4f}" if np.isfinite(s.raw_coherence[i]) else "—",
                f"{s.votes[i]}/4" if len(s.starts) else "—",
                REASONS.get(s.reasons[i], i18n.text("Retained")),
            ]
            if s.accepted[i]:
                vals[2:4] = [
                    f"{abs(s.transfer[i]):.4g}",
                    f"{np.angle(s.transfer[i], deg=True):+.2f}",
                ]
            for j, text in enumerate(vals):
                item = QTableWidgetItem(text)
                if j == 4 and not s.accepted[i]:
                    item.setToolTip(
                        i18n.text("Raw value · frequency excluded from transfer")
                    )
                self.table.setItem(i, j, item)
        if r.step and r.curve is not None and r.blocks is not None:
            m = r.step
            settling = (
                f"{m.settling_ms:.2f} ms"
                if m.settling_ms is not None
                else i18n.text("Not observed", context="response")
            )
            spread = float(np.ptp(r.blocks, axis=0).max())
            self.info.setText(
                i18n.text(
                    "Wiener · experimental reconstruction on {0} ms · plateau {1} · rise time 10–90% {2} ms · Overshoot {3} % · settling ±2% {4}\nMin–max envelope over 4 time blocks · maximum deviation {5} for a single step"
                ).format(
                    f"{1000 * (len(r.curve) - 1) / s.rate:.1f}",
                    f"{m.plateau:.3f}",
                    f"{m.rise_ms:.2f}",
                    f"{m.overshoot_pct:.2f}",
                    f"{settling}",
                    f"{spread:.3f}",
                )
            )
        else:
            self.info.setText(
                i18n.text("Wiener · reconstruction not available · ")
                + REASONS[r.refusal]
            )

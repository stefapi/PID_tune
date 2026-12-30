"""Review Acro candidates and their influence without mutating the tracking result."""

import numpy as np
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
)

from pid_tune import i18n

from ..analysis.maneuvers import influence
from .response import label
from .series import COLORS, Curves, Series

REASONS = {
    "weak": i18n.text("Low entry"),
    "few": i18n.text("< 3 groups"),
    "dominant": i18n.text("Weight > 50 %"),
    "effective": i18n.text("Effective count < 2.5"),
    "coherence": i18n.text("Coherence < 0.80"),
    "dispersion": "Δ > 15 %",
    "": i18n.text("retained"),
}
KINDS = {
    "attack": i18n.text("Onsets"),
    "stop": i18n.text("Stops"),
    "reverse": i18n.text("Inversions"),
}
GAS = [
    i18n.text("Throttle < 30 %"),
    i18n.text("Throttle 30–60%"),
    i18n.text("Throttle ≥ 60%"),
    i18n.text("Unknown throttle"),
]


def number(v, digits=1):
    return "—" if v is None or not np.isfinite(v) else f"{v:.{digits}f}"


def table(headings):
    grid = QTableWidget(0, len(headings))
    grid.setHorizontalHeaderLabels(headings)
    grid.verticalHeader().hide()
    grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    return grid


class ManeuverDialog(QDialog):
    def __init__(self, parent, analysis, labels) -> None:
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Candidates’ maneuvers · Free Acro"))
        self.resize(1020, 735)
        self.analysis = analysis
        self.labels = labels
        self.excluded: set[tuple[int, int]] = set()
        self.target = None
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        layout.addLayout(controls)

        def combo(values):
            box = QComboBox()
            box.addItems(values)
            controls.addWidget(box)
            return box

        self.axis = combo(list(labels.values()))
        self.kind = combo(list(KINDS.values()))
        self.direction = combo(
            [
                i18n.text("Both directions", context="maneuvers"),
                i18n.text("Positive"),
                i18n.text("Negative"),
            ]
        )
        self.gas = combo([i18n.text("All throttle"), *GAS])
        self.rails = combo(
            [
                i18n.text("All margins"),
                i18n.text("Limit reached"),
                i18n.text("Positive margin"),
                i18n.text("Unknown Margin"),
            ]
        )
        self.amplitude = combo([i18n.text("Any amplitude"), "100–300 °/s", "≥ 300 °/s"])
        self.cross = combo(
            [
                i18n.text("All axes"),
                i18n.text("Isolated"),
                i18n.text("Combined"),
                i18n.text("Unknown"),
            ]
        )
        self.cross.setToolTip(
            i18n.text(
                "Isolated axis if the other two setpoint remain at 20°/s or less in the context."
            )
        )
        self.summary = label()
        self.summary.setObjectName("eyebrow")
        layout.addWidget(self.summary)
        self.events = table(
            [
                i18n.text("Group"),
                i18n.text("Time"),
                i18n.text("Peak °/s"),
                i18n.text("Duration ms"),
                i18n.text("Throttle %"),
                i18n.text("rpm"),
                i18n.text("Margin%"),
                "RMS °/s",
                i18n.text("Variance °/s"),
                i18n.text("Rebound °/s"),
            ]
        )
        layout.addWidget(self.events, 2)
        self.events.currentCellChanged.connect(self.choose)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.exclude = QPushButton(i18n.text("Exclude the group"))
        self.exclude.clicked.connect(self.toggle)
        actions.addWidget(self.exclude)
        self.reset = QPushButton(i18n.text("Undo exclusions"))
        self.reset.clicked.connect(self.restore)
        actions.addWidget(self.reset)
        actions.addStretch()
        self.open_button = QPushButton(i18n.text("Open in Curves"))
        self.open_button.clicked.connect(self.navigate)
        actions.addWidget(self.open_button)
        self.detail = label()
        layout.addWidget(self.detail)
        self.tabs = QTabWidget()
        self.plot = Curves()
        self.freq = table(
            [
                "Hz",
                i18n.text("Weight%"),
                i18n.text("Effective N"),
                i18n.text("Coherence"),
                "Δ max %",
                i18n.text("Maneuvers"),
                i18n.text("Quarters"),
                "Welch",
                i18n.text("Delay ms"),
            ]
        )
        self.tabs.addTab(self.plot, i18n.text("Setpoint and gyro"))
        self.tabs.addTab(self.freq, i18n.text("Frequency Influence"))
        layout.addWidget(self.tabs, 3)
        self.note = label()
        self.note.setObjectName("muted")
        layout.addWidget(self.note)
        self.tabs.currentChanged.connect(self.describe)
        self.axis.setCurrentIndex(
            next((i for i, a in enumerate(analysis.axes) if a.maneuvers), 0)
        )
        self.axis.currentIndexChanged.connect(self.select_axis)
        for box in (
            self.kind,
            self.gas,
            self.direction,
            self.rails,
            self.amplitude,
            self.cross,
        ):
            box.currentIndexChanged.connect(self.refresh)
        self.select_axis()

    def select_axis(self):
        items = self.analysis.axes[self.axis.currentIndex()].maneuvers
        self.kind.blockSignals(True)
        for i, k in enumerate(KINDS):
            self.kind.setItemText(i, f"{KINDS[k]} ({sum(e.kind == k for e in items)})")
        self.kind.setCurrentIndex(
            next((i for i, k in enumerate(KINDS) if any(e.kind == k for e in items)), 0)
        )
        self.kind.blockSignals(False)
        self.refresh()

    def matches(self, e):
        rail = 3 if e.margin is None else 1 if e.margin <= 0 else 2
        cross = (
            3
            if len(e.secondary) < 2
            else 1
            if max(v for _, v in e.secondary) <= 20
            else 2
        )
        return (
            self.cross.currentIndex() in (0, cross)
            and e.kind == tuple(KINDS)[self.kind.currentIndex()]
            and self.direction.currentIndex() in (0, 1 if e.command > 0 else 2)
            and self.rails.currentIndex() in (0, rail)
            and self.gas.currentIndex() in (0, 4 if e.gas_band < 0 else e.gas_band + 1)
            and self.amplitude.currentIndex() in (0, 1 if abs(e.command) < 300 else 2)
        )

    def refresh(self, *_, row=0):
        i = self.axis.currentIndex()
        axis = self.analysis.axes[i]
        self.items = [e for e in axis.maneuvers if self.matches(e)]
        active = [e for e in self.items if (i, e.group) not in self.excluded]
        self.result = (
            influence(active, axis.response.spectrum) if axis.response else None
        )
        self.events.blockSignals(True)
        self.events.setRowCount(len(self.items))
        for j, e in enumerate(self.items):
            excluded = (i, e.group) in self.excluded
            for col, text in enumerate(
                (
                    ("Excl. " if excluded else "") + str(e.group),
                    number(e.at_us / 1e6, 3),
                    number(e.command),
                    number(e.transition_ms),
                    number(e.throttle),
                    number(e.rpm, 0),
                    number(e.margin),
                    number(e.rms),
                    number(e.transition_error),
                    number(e.rebound),
                )
            ):
                self.events.setItem(j, col, QTableWidgetItem(text))
        self.events.blockSignals(False)
        self.reset.setEnabled(bool(self.excluded))
        self.open_button.setEnabled(bool(self.items))
        self.exclude.setEnabled(bool(self.items))
        n = len({e.group for e in active})
        used = len(self.result.groups) if self.result else 0
        self.summary.setText(
            i18n.text(
                "{0} / {1} including candidates · {2} groups · {3} spectral groups · local exclusions at this window"
            ).format(f"{len(active)}", f"{len(self.items)}", f"{n}", f"{used}")
        )
        if self.items:
            self.events.blockSignals(True)
            self.events.setCurrentCell(row, 0)
            self.events.blockSignals(False)
        self.choose(row if self.items else -1)
        self.describe()

    def choose(self, row, *_):
        if row < 0:
            self.plot.display([], (), "", i18n.text("No comparable maneuver"))
            self.detail.setText(
                i18n.text(
                    "Change filters or select a longer Acro range with repeated transitions."
                )
            )
            self.freq.setRowCount(0)
            return
        e = self.items[row]
        excluded = (self.axis.currentIndex(), e.group) in self.excluded
        self.exclude.setText(
            i18n.text("Reintegrate the group")
            if excluded
            else i18n.text("Exclude the group")
        )
        others = " · ".join(f"{self.labels[k]} {v:.1f} °/s" for k, v in e.secondary)
        message = i18n.text(
            "Group {0} · frames {1}–{2} · Secondary peaks · {3}"
        ).format(
            f"{e.group}",
            f"{e.first}",
            f"{e.stop - 1}",
            f"{others or i18n.text('unknown', context='maneuvers')}",
        )
        if e.crossings is not None:
            message += i18n.text(" · {0} alternations over 50 ms").format(
                f"{e.crossings}"
            )
        if e.x is None:
            message += i18n.text(" · Short window or irregular clock")
        self.detail.setText(message)
        self.plot.display(
            [
                Series(e.time_ms, (v,), color)
                for v, color in zip((e.target, e.gyro), COLORS)
            ],
            ("°/s",),
            "ms",
            "",
        )
        v = self.result
        self.freq.setRowCount(len(v.frequency) if v else 0)
        if not v:
            return
        group = np.flatnonzero(v.groups == e.group)
        for j, hz in enumerate(v.frequency):
            share = (
                100 * v.shares[group[0], j]
                if len(group) and v.effective[j] > 0
                else None
            )
            for col, text in enumerate(
                (
                    number(hz, 2),
                    number(share),
                    number(v.effective[j], 2),
                    number(v.coherence[j], 3),
                    number(100 * v.deviation[j]),
                    REASONS[v.reasons[j]],
                    f"{v.votes[j]}/4",
                    i18n.text("retained") if v.historical[j] else "—",
                    number(v.delay_ms[j], 3),
                )
            ):
                item = QTableWidgetItem(text)
                if col == 1:
                    item.setToolTip(
                        " · ".join(
                            f"G{g} {w:.1%}"
                            for g, w in zip(v.groups, v.shares[:, j], strict=True)
                        )
                    )
                if col == 8 and np.isfinite(v.delay_ms[j]):
                    item.setToolTip(
                        i18n.text("Slope over {0}–{1} Hz").format(
                            f"{v.frequency[j - 2]:.2f}", f"{v.frequency[j + 2]:.2f}"
                        )
                    )
                self.freq.setItem(j, col, item)

    def describe(self):
        if self.tabs.currentIndex():
            text = i18n.text(
                "Weight of the selected group in the set power. Δ max measures the relative variation of the transfer by removing a group. Quarts and Welch focus on the initial selection. Apparent delay on five adjacent lines, limit to the overflight."
            )
            if self.result and len(self.result.groups) >= 3:
                text = (
                    i18n.text("{0} / {1} Exploratory lines selected. ").format(
                        f"{self.result.accepted.sum()}", f"{len(self.result.frequency)}"
                    )
                ) + text
            if not self.result or len(self.result.groups) < 3:
                text = (
                    i18n.text(
                        "Repeatability not available · at least three comparable spectral groups are required. "
                    )
                    + text
                )
        else:
            text = i18n.text(
                "Teal setpoint · orange gyro · time zero at the final threshold. Mean error follows the transition direction. A margin ≤ 0 indicates a motor output limit."
            )
            parts = []
            for band in (0, 1, 2, -1):
                rms = [
                    e.rms
                    for e in self.items
                    if e.gas_band == band
                    and (self.axis.currentIndex(), e.group) not in self.excluded
                ]
                if rms:
                    q = np.percentile(rms, [25, 50, 75])
                    parts.append(
                        f"{GAS[band]} ({len(rms)}) {q[1]:.1f}"
                        + (f" [{q[0]:.1f}–{q[2]:.1f}]" if len(rms) > 1 else "")
                    )
            if parts:
                text += i18n.text("\nMedian RMS [Q1–Q3] in °/s · ") + " · ".join(parts)
        self.note.setText(text)

    def toggle(self):
        row = self.events.currentRow()
        key = (self.axis.currentIndex(), self.items[row].group)
        self.excluded.symmetric_difference_update({key})
        self.refresh(row=row)

    def restore(self):
        self.excluded.clear()
        self.refresh()

    def navigate(self):
        e = self.items[self.events.currentRow()]
        self.target = (self.axis.currentIndex(), e.first, e.stop)
        self.accept()

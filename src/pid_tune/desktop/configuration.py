"""Pairwise settings inspector shared by Drone Profiles and witness search."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from pid_tune import i18n

from ..analysis.configuration import compare, fingerprints
from .maneuvers import table
from .response import label
from .stop_response import fill

GROUPS = {
    "session": i18n.text("Session"),
    "hardware": i18n.text("Equipment"),
    "pid": i18n.text("PID and F"),
    "rates": "Rates",
    "tpa": "TPA",
    "filters": i18n.text("Filters"),
    "motors": i18n.text("Motors"),
    "logging": i18n.text("Recording"),
}
STATES = {
    "same": i18n.text("Identical"),
    "changed": i18n.text("Modified"),
    "missing": i18n.text("Absent"),
    "unsupported": i18n.text("Not supported"),
    "invalid": i18n.text("Invalid"),
    "ambiguous": i18n.text("Contradictory aliases"),
    "source": i18n.text("Source not compatible"),
    "unit": i18n.text("Incompatible unit"),
    "family": i18n.text("Firmwares incompatible"),
    "rates_type": i18n.text("Different or unknown spleen pattern"),
    "disabled": i18n.text("Off"),
    "zero": i18n.text("Zero"),
    "present": i18n.text("Enquiry"),
}
UNITS = {
    "raw": i18n.text("raw"),
    "count": i18n.text("count"),
    "enum": "code",
    "bool": i18n.text("Boolean"),
    "poles": i18n.text("poles"),
    "deg/s": "°/s",
    "in": i18n.text("inches"),
}
LABELS = {
    "board": i18n.text("Logged board"),
    "modes": i18n.text("Observed modes"),
    "firmware": "Firmware",
    "nominal_hz": i18n.text("Nominal sample rate"),
    "measured_hz": i18n.text("Measured sample rate"),
    "rpm.poles": i18n.text("RPM analysis poles"),
    "hardware.board": i18n.text("Confirmed board"),
    "hardware.poles": i18n.text("Confirmed poles"),
    "hardware.props": i18n.text("Propellers"),
    "hardware.battery": i18n.text("Battery"),
    "hardware.esc": "ESC",
    "hardware.motors": i18n.text("Motors"),
    "hardware.mass_g": i18n.text("Weight"),
    "hardware.size_in": i18n.text("Size"),
    "hardware.kv_rpm_per_v": "KV",
}


def title(f):
    return f"{f.log.get('file') or f.key[0][:10]} · {f.log.get('index') or '@' + str(f.key[1])} · {f.log.get('craft') or i18n.text('Unknown name')} · {f.key[0][:8]}"


def display(v):
    if v.state == "disabled":
        return i18n.text("Off (0)")
    return (
        str(v.value).replace("chirp_requested", i18n.text("CHIRP requested"))
        if v.value is not None
        else STATES[v.state]
    )


def signed(x):
    return "—" if x is None else f"{x:+.6g}" if x else "0"


class ConfigurationDialog(QDialog):
    def __init__(self, parent, flights, active):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Comparison of settings · A and B"))
        self.resize(1120, 710)
        self.flights = flights
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.a, self.b = QComboBox(), QComboBox()
        for name, box in (
            (i18n.text("Reference A"), self.a),
            (i18n.text("Flight B"), self.b),
        ):
            top.addWidget(QLabel(name))
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            box.addItems([title(f) for f in flights])
            top.addWidget(box, 1)
        self.swap = QPushButton(i18n.text("Reverse A/B"))
        self.swap.clicked.connect(self.invert)
        top.addWidget(self.swap)
        self.warning = label()
        layout.addWidget(self.warning)
        self.summary = label()
        layout.addWidget(self.summary)
        filters = QHBoxLayout()
        layout.addLayout(filters)
        self.group = QComboBox()
        self.group.addItem(i18n.text("All families"))
        for key, text in GROUPS.items():
            self.group.addItem(text, key)
        self.mode = QComboBox()
        self.mode.addItems(
            [
                i18n.text("Modified", context="configuration"),
                i18n.text("All fields"),
                i18n.text("Not comparable"),
                i18n.text("Same"),
            ]
        )
        self.search = QLineEdit()
        self.search.setPlaceholderText(i18n.text("Search for a setting or its alias"))
        filters.addWidget(self.group)
        filters.addWidget(self.mode)
        filters.addWidget(self.search, 1)
        self.grid = table(
            [
                i18n.text("Family"),
                i18n.text("Parameter"),
                "A",
                "B",
                i18n.text("Unit"),
                "B − A",
                i18n.text("Relative difference"),
                i18n.text("State"),
            ]
        )
        for column, width in ((0, 130), (1, 230), (4, 84), (5, 85), (6, 108), (7, 175)):
            self.grid.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeMode.Interactive
            )
            self.grid.setColumnWidth(column, width)
        layout.addWidget(self.grid, 1)
        self.detail = label()
        layout.addWidget(self.detail)
        self.grid.currentCellChanged.connect(self.select)
        self.group.currentIndexChanged.connect(self.filter)
        self.mode.currentIndexChanged.connect(self.filter)
        self.search.textChanged.connect(self.filter)
        self.a.setCurrentIndex(flights.index(active))
        self.b.setCurrentIndex(int(self.a.currentIndex() == 0))
        for box in (self.a, self.b):
            box.currentIndexChanged.connect(self.update_pair)
        self.update_pair()

    def invert(self):
        i, j = self.a.currentIndex(), self.b.currentIndex()
        with QSignalBlocker(self.a), QSignalBlocker(self.b):
            self.a.setCurrentIndex(j)
            self.b.setCurrentIndex(i)
        self.update_pair()

    def update_pair(self):
        a, b = (self.flights[box.currentIndex()] for box in (self.a, self.b))
        for box in (self.a, self.b):
            box.setToolTip(box.currentText())
        self.rows = []
        self.summary.clear()
        self.summary.setToolTip("")
        if a.key == b.key:
            self.warning.setText(i18n.text("Same session · choose another flight."))
            self.filter()
            return
        if not a.uid or not b.uid:
            note = i18n.text("Identity not confirmed")
        elif a.uid != b.uid:
            note = i18n.text("Separate drones")
        else:
            note = i18n.text("Same profile confirmed")
        self.warning.setText(
            note
            + i18n.text(
                " · Descriptive comparison of recorded values. The deviations do not demonstrate the effect of setting."
            )
        )
        self.rows = list(compare(a, b))
        changed = sum(r.status == "changed" for r in self.rows)
        same = sum(r.status == "same" for r in self.rows)
        changes = sum(
            r.status == "changed" and r.group not in ("session", "hardware")
            for r in self.rows
        )
        self.summary.setText(
            i18n.text(
                "{0} of which {1} settings ·   {2} identical ·   {3} non-comparable · The percentage differences are in points."
            ).format(
                f"{changed}",
                f"{changes}",
                f"{same}",
                f"{len(self.rows) - changed - same}",
            )
        )
        self.summary.setToolTip(
            i18n.text("Marks of comparable settings only\n")
            + "\n".join(
                x or i18n.text("None", context="configuration")
                for x in fingerprints(self.rows)
            )
        )
        self.filter()

    def filter(self):
        text = self.search.text().strip().casefold()
        mode = self.mode.currentIndex()
        self.grid.setRowCount(0)
        self.visible_rows = []
        lines = []
        for r in self.rows:
            if self.group.currentData() and self.group.currentData() != r.group:
                continue
            if not (
                r.status == "changed",
                True,
                r.status not in ("changed", "same"),
                r.status == "same",
            )[mode]:
                continue
            key = LABELS.get(r.key, r.key)
            if text not in f"{key} {r.key} {r.a.source} {r.b.source}".casefold():
                continue
            self.visible_rows.append(r)
            lines.append(
                [
                    GROUPS[r.group],
                    key,
                    display(r.a),
                    display(r.b),
                    UNITS.get(r.unit, r.unit),
                    signed(r.delta),
                    signed(r.relative) + " %" if r.relative is not None else "—",
                    STATES[r.status],
                ]
            )
        fill(self.grid, lines)
        if lines:
            self.grid.selectRow(0)
        else:
            self.detail.setText(i18n.text("No field for this selection."))

    def select(self, row, *_):
        if row < 0:
            return
        r = self.visible_rows[row]
        self.detail.setText(
            f"{r.key} · {STATES[r.status]}\n"
            + "\n".join(
                f"{side} · {v.source or '—'} · {v.raw or '—'} · {STATES[v.state]}"
                for side, v in (("A", r.a), ("B", r.b))
            )
        )

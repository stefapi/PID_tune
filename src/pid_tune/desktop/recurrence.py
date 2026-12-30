"""Read-only comparison of exploratory trials from whole Acro sessions."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout

from pid_tune import i18n

from ..advisor.recurrence import review
from ..analysis.witnesses import source
from .analysis_dialog import AnalysisDialog, Worker
from .gesture_check import GestureCheck
from .maneuvers import table
from .robustness import peak_note
from .stop_response import fill
from .variation import TITLE as VARIATION_TITLE
from .variation import Variation
from .welcome import paragraph

TITLE = i18n.text("Suggestions across flights")
ISSUES = {
    "hardware": i18n.text("Different or unknown equipment"),
    "firmware": i18n.text("Different version, map or frequency"),
    "same_file": i18n.text("File already used"),
    "clock": i18n.text("Invalid clock"),
    "acro": i18n.text("No free Acro"),
    "settings": i18n.text("Recorded settings differ"),
}


def values(h):
    if not h:
        return ("—", "—", "—")
    unit = " " + h.unit if h.unit in ("Hz", "%") else ""
    bounds = str(h.lower) if h.lower == h.upper else f"{h.lower}–{h.upper}"
    return (f"{h.current}{unit}", f"{h.value}{unit}", bounds + unit)


class Recurrence(AnalysisDialog):
    progress = Signal(int, int, str)

    def __init__(self, parent, cache, sessions, active):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.resize(960, 630)
        self.cache = cache
        self.sessions = {source(s): s for s in sessions}
        self.progress.connect(self.update_progress)
        self.worker = Worker(self, review, cache, sessions, active, self.progress.emit)
        self.worker.finished.connect(self.finished_analysis)
        layout = QVBoxLayout(self)
        self.message = paragraph(i18n.text("Analyzing session evidence…"))
        layout.addWidget(self.message)
        numbers = [i18n.text("Current"), i18n.text("First trial"), i18n.text("Range")]
        self.summary = table(
            [i18n.text("Parameter"), *numbers, i18n.text("Other matching files")]
        )
        self.details = table(
            [i18n.text("File · Session"), *numbers, i18n.text("Decision")]
        )
        self.note = paragraph("")
        layout.addWidget(self.summary, 1)
        layout.addWidget(self.details, 1)
        layout.addWidget(self.note)
        self.gestures = QPushButton(i18n.text("Check maneuvers"))
        self.gestures.hide()
        self.gestures.clicked.connect(self.check_maneuvers)
        actions = QHBoxLayout()
        actions.addWidget(self.gestures)
        self.variation = QPushButton(VARIATION_TITLE)
        self.variation.hide()
        self.variation.clicked.connect(self.show_variation)
        actions.addWidget(self.variation)
        layout.addLayout(actions)
        self.close_button = QPushButton(i18n.text("Cancel"))
        self.close_button.clicked.connect(self.reject)
        layout.addWidget(self.close_button)
        self.summary.currentCellChanged.connect(self.draw)
        self.details.currentCellChanged.connect(self.show_note)

    def update_progress(self, index, total, name):
        if self.close_button.isEnabled() and self.worker.isRunning():
            self.message.setText(
                f"{i18n.text('Analyzing')} · {index} / {total} · {name}"
            )

    def finished_analysis(self):
        if not self.close_button.isEnabled():
            self.reject()
            return
        self.close_button.setText(i18n.text("Close"))
        result = self.worker.result
        if not result:
            self.message.setText(
                self.worker.error or i18n.text("Analysis interrupted.")
            )
            return
        active = result.active
        self.keys = list(active.trials)
        self.rows = [active, *result.others]
        title = i18n.text("Active flight") + " · " + active.label
        if not self.keys:
            self.message.setText(
                title + " · " + (ISSUES.get(active.issue) or i18n.text("No target"))
            )
            self.summary.hide()
            self.draw()
            return
        self.message.setText(
            title
            + " · "
            + i18n.text("Low confidence")
            + "\n"
            + i18n.text(
                "Each other file counts once. All comparable sessions must repeat the same trial and range, including without the peak. Agreement does not validate the setting."
            )
        )
        rows = []
        for key, h in active.trials.items():
            n, total = result.support(key)
            rows.append((key, *values(h), f"{n} / {total}" if total else "—"))
        if not any(not row.issue for row in result.others):
            self.message.setText(
                title
                + " · "
                + i18n.text("Low confidence")
                + "\n"
                + i18n.text("Two independent files are required.")
                + " "
                + i18n.text("Identical recorded settings")
            )
        else:
            self.gestures.show()
            self.variation.show()
            self.message.setText(
                self.message.text()
                + "\n"
                + i18n.text("Select another flight below to compare matched stops.")
            )
        fill(self.summary, rows)
        self.summary.setCurrentCell(0, 0)

    def selected(self):
        i = self.summary.currentRow()
        return self.keys[i] if i >= 0 else None

    def draw(self):
        key = self.selected()
        ref = self.rows[0].trials.get(key)
        rows = []
        for row in self.rows:
            trial = row.trials.get(key)
            if row.issue:
                state = ISSUES[row.issue]
            elif row is self.rows[0]:
                state = i18n.text("Active flight")
            elif not ref:
                state = i18n.text("Not comparable")
            elif not trial:
                state = i18n.text("Absent")
            elif ref.matches(trial):
                state = i18n.text("Identical")
            else:
                state = i18n.text("Range not confirmed")
            rows.append((row.label, *values(trial), state))
        fill(self.details, rows)
        self.details.setCurrentCell(0, 0)
        self.show_note()

    def show_variation(self):
        key = self.selected()
        if not key:
            return
        sessions = [self.sessions[row.key] for row in self.rows if not row.issue]
        active = self.rows[0]
        Variation(
            self, self.cache, sessions, active.key, active.trials[key].axes, key
        ).run_analysis()

    def check_maneuvers(self):
        index = self.details.currentRow()
        key = self.selected()
        if index <= 0 or self.rows[index].issue or not key:
            return
        pair = [self.sessions[self.rows[i].key] for i in (0, index)]
        GestureCheck(
            self, self.cache, pair, self.rows[0].trials[key].axes, key, minimum=None
        ).run_analysis()

    def show_note(self):
        index = self.details.currentRow()
        self.gestures.setEnabled(
            index > 0 and not self.rows[index].issue and bool(self.selected())
        )
        if index < 0:
            return
        trial = self.rows[index].trials.get(self.selected())
        self.note.setText(
            peak_note(trial.peak) if trial else self.details.item(index, 4).text()
        )

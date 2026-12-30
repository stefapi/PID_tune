"""Offline flight examples and opt-in, observer-timed pilot exercises."""

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from time import monotonic_ns
from uuid import uuid4

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from .. import __version__
from ..storage.exports import atomic_text

EXAMPLES = ("20250907_aosmini_00.bbl", "20250918_aosmini_00.bbl")


@dataclass(frozen=True)
class Exercise:
    title: str
    task: str
    steps: tuple[str, ...]
    check: str


EXERCISES = (
    Exercise(
        i18n.text("Identify a rebound"),
        i18n.text(
            "Find a roll stop with a possible rebound in A. Show a comparable stop and return to the original maneuver in Curves. How can you tell a new command from a rebound?"
        ),
        (
            i18n.text(
                "Open A and wait for the dashboard to detect maneuvers. Click the roll stops to select a possible rebound."
            ),
            i18n.text(
                "In Events, note the frame where the stick returns to neutral. Open Measurements and find a similar maneuver in this flight."
            ),
            i18n.text(
                "Check setpoint and throttle before the stop. Use Compare A/B to compare gyro traces. If no reference is available, review the rejected matches or try another stop."
            ),
            i18n.text(
                "Close the dialogs. On the original row, choose Open in Curves. Inspect the setpoint after the return to neutral and the gyro trace around the cursor."
            ),
        ),
        i18n.text(
            "With no exclusions, A has 3 possible rebounds in 8 complete roll stops. A new setpoint can interrupt the observation. A rebound alone does not establish a PID problem."
        ),
    ),
    Exercise(
        i18n.text("Relate noise to motor RPM"),
        i18n.text(
            "Find a noisy roll interval in A. Show a spectral peak that follows motor 1 and locate a source window. Which filter is listed?"
        ),
        (
            i18n.text(
                "In Curves (Alt+2), select the entire flight. In Filters and noise (Alt+4), select Roll and the unfiltered gyro, then analyze the range."
            ),
            i18n.text(
                "Locate a bright area in the spectrogram. Open Throttle, RPM and peaks. Select mechanical RPM and motor 1. Compare tracks H1 to H3 with the heatmap."
            ),
            i18n.text(
                "Select a populated cell, then Source and Open in Curves. Gray means no data. Zoom in on the peak and run the analysis again."
            ),
            i18n.text(
                "Open Gyro before/after, then Filter chain. Compare the overall measurement with the individual filter stages listed."
            ),
        ),
        i18n.text(
            "Across the full flight, the track near H1 spans approximately 124 to 597 Hz. Gyro LPF 2 is a PT1 at 800 Hz. Matching frequencies alone do not prove a fault. The full range includes CHIRP segments."
        ),
    ),
    Exercise(
        i18n.text("Compare two flights and export data"),
        i18n.text(
            "Compare roll in A and B under similar conditions. Show the settings, spectra and available responses. Export one range and explain how you selected it."
        ),
        (
            i18n.text(
                "Import A and B together. In a test library, create an AOS practice profile under Drones and link each flight to it. This association does not establish physical identity."
            ),
            i18n.text(
                "In Compare (Alt+8), select both flights, use A as the reference and open Settings. Check for missing values and compare sample rates."
            ),
            i18n.text(
                "Select roll, both entire flights and 20–500 Hz. Click Compare. Check shared throttle bins and the usable response band. Note any rejected measurements."
            ),
            i18n.text(
                "Close the comparison and open A in Curves. Set the relative start time in seconds and duration in ms. Select channels and export CSV. Check the native and relative time columns in µs."
            ),
        ),
        i18n.text(
            "This pair has 84 identical components, no changes and one unavailable component. The CSV contains the frames in the selected view. A tracking difference cannot be attributed to an unchanged setting."
        ),
    ),
    Exercise(
        i18n.text("Verify advice before and after a flight"),
        i18n.text(
            "Identify the limits of the roll rebound check on A. Freeze the reference and inspect B. Show the change in reverse peak and a secondary metric. What can you conclude about P?"
        ),
        (
            i18n.text(
                "In a test library, link A and B to the same practice profile before freezing A. This exercise requires no changes to the drone."
            ),
            i18n.text(
                "On A, open Advisor evidence (Alt+7). Select the roll rebound candidate. Review blockers and counterexamples, then inspect the source curves."
            ),
            i18n.text(
                "Open Before/after from the check or Compare. Select A, the rebound candidate, roll, rollPID.P and a decrease in reverse peak. Freeze reference A to save the evidence."
            ),
            i18n.text(
                "In Records, choose B and evaluate it. Review frozen settings, compare the target and post-stop RMS error, and open the evidence for both flights."
            ),
        ),
        i18n.text(
            "At frames 460058 and 583605 with no exclusions, the reverse peak falls from 109.50 to 3.40 °/s and RMS error drops from 32.22 to 6.60 °/s. P stays at 33. This comparison does not justify raising or lowering P."
        ),
    ),
)


def example_folder() -> Path:
    base = (
        Path(sys.executable).parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parents[3]
    )
    return base / "data/blackbox/chirp"


def example_paths(folder: Path) -> list[Path]:
    paths = [folder / name for name in EXAMPLES]
    return paths if all(p.is_file() for p in paths) else []


class Guide(QDialog):
    running = Signal(bool)

    def __init__(self, host) -> None:
        super().__init__(host)
        self.host = host
        self.app = QApplication.instance()
        assert self.app is not None
        self.setWindowTitle(i18n.text("Offline guide · PID Tune"))
        self.resize(620, 560)
        self.start_ns: int | None = None
        self.proof_ms: int | None = None
        self.seen: set[int] = set()
        self.picker = QComboBox()
        for i, exercise in enumerate(EXERCISES, 1):
            self.picker.addItem(f"{i} · {exercise.title}")
        layout = QVBoxLayout(self)
        layout.addWidget(self.picker)
        self.brief = QLabel()
        self.brief.setWordWrap(True)
        layout.addWidget(self.brief)
        self.examples = QPushButton(i18n.text("Open both AOS Mini examples…"))
        self.examples.clicked.connect(self.open_examples)
        layout.addWidget(self.examples)
        self.instructions = QTextBrowser()
        layout.addWidget(self.instructions, 1)
        self.feedback = QWidget()
        form = QVBoxLayout(self.feedback)
        form.setContentsMargins(0, 0, 0, 0)
        self.outcome = QComboBox()
        self.outcome.addItems(
            [
                i18n.text("Conclusion to be qualified"),
                i18n.text("Correct interpretation"),
                i18n.text("Misinterpretation"),
                i18n.text("Uncertain conclusion"),
            ]
        )
        form.addWidget(self.outcome)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText(
            i18n.text(
                "Evidence shown, interpretation or blocking observed. Do not enter any personal data."
            )
        )
        form.addWidget(self.notes)
        layout.addWidget(self.feedback)
        self.feedback.hide()
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.info)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.help_button = QPushButton(i18n.text("See step-by-step"))
        self.help_button.clicked.connect(self.reveal)
        self.begin = QPushButton(i18n.text("Start timer"))
        self.begin.clicked.connect(self.start)
        self.stop = QPushButton(i18n.text("No evidence"))
        self.stop.clicked.connect(lambda: self.finish(False))
        self.save = QPushButton(i18n.text("Save locally"))
        self.save.clicked.connect(self.record)
        self.discard = QPushButton(i18n.text("Discard results"))
        self.discard.clicked.connect(self.reset)
        for button in (
            self.help_button,
            self.begin,
            self.stop,
            self.discard,
            self.save,
        ):
            button.setAutoDefault(False)
            buttons.addWidget(button)
        self.picker.currentIndexChanged.connect(self.reset)
        self.reset()

    def reset(self):
        self.picker.setEnabled(True)
        self.examples.show()
        self.help_button.show()
        self.help_button.setEnabled(True)
        self.begin.show()
        self.stop.hide()
        self.save.hide()
        self.discard.hide()
        self.notes.clear()
        self.feedback.hide()
        self.instructions.show()
        self.instructions.setPlainText(
            i18n.text(
                "A · {0}\nB · {1}\n\nThese logs are available in project data/blackbox/chirp. Use a test library for associations and records.\n\nFor an observed trial, open the flights before timing. Press F8 as soon as the requested evidence is visible, even in a dialogue. Return to the guide with F2 to record the conclusion or finish without proof."
            ).format(f"{EXAMPLES[0]}", f"{EXAMPLES[1]}")
        )
        self.brief.setText(EXERCISES[self.picker.currentIndex()].task)
        self.examples.setToolTip("A · " + EXAMPLES[0] + "\nB · " + EXAMPLES[1])
        self.info.setText(
            i18n.text(
                "Nothing is sent. Results are saved locally only when you click Save locally."
            )
        )

    def reveal(self):
        index = self.picker.currentIndex()
        self.seen.add(index)
        exercise = EXERCISES[index]
        self.instructions.setHtml(
            "".join(
                f"<p><b>{i}.</b> {step}</p>" for i, step in enumerate(exercise.steps, 1)
            )
            + (i18n.text("<h3>Control points</h3>{0}").format(f"{exercise.check}"))
        )
        self.help_button.setEnabled(False)
        self.info.setText(
            i18n.text("Timer running · F8 to mark evidence · help viewed")
            if self.start_ns is not None
            else i18n.text(
                "The results will show that you viewed the guide for this exercise."
            )
        )

    def open_examples(self):
        if self.host.worker:
            self.info.setText(i18n.text("Wait for the end of the current import."))
            return
        folder = example_folder()
        paths = example_paths(folder)
        if not paths:
            chosen = QFileDialog.getExistingDirectory(
                self,
                i18n.text("Folder containing both AOS Mini examples"),
            )
            if not chosen:
                return
            paths = example_paths(Path(chosen))
        if not paths:
            self.info.setText(
                i18n.text("Both A and B files are required. The current batch is kept.")
            )
            return
        self.host.load(paths)
        self.hide()

    def start(self):
        if self.host.worker:
            self.info.setText(
                i18n.text("Wait for the import to finish before starting.")
            )
            return
        self.picker.setEnabled(False)
        self.proof_ms = None
        self.examples.hide()
        self.begin.hide()
        self.stop.show()
        self.info.setText(
            i18n.text(
                "Timer running · Press F8 when you see the evidence or choose No evidence if blocked."
            )
        )
        self.start_ns = monotonic_ns()
        self.app.installEventFilter(self)
        self.running.emit(True)
        self.hide()

    def shutdown(self):
        if self.start_ns is not None:
            self.app.removeEventFilter(self)
            self.start_ns = None
            self.running.emit(False)
        self.hide()

    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(obj, QWidget)
            and (
                obj is self.host
                or self.host.isAncestorOf(obj)
                or obj.window() is QApplication.activeModalWidget()
            )
            and event.key() == Qt.Key.Key_F8
            and not event.isAutoRepeat()
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            self.finish(True)
            return True
        return False

    def finish(self, found=False):
        if self.start_ns is None:
            return
        self.duration_ms = (monotonic_ns() - self.start_ns) // 1_000_000
        self.proof_ms = self.duration_ms if found else None
        self.start_ns = None
        self.app.removeEventFilter(self)
        self.running.emit(False)
        self.stop.hide()
        self.help_button.hide()
        self.instructions.hide()
        self.feedback.show()
        self.outcome.setCurrentIndex(0)
        self.outcome.setEnabled(found)
        self.notes.clear()
        self.save.show()
        self.discard.show()
        result = i18n.text("Evidence reported") if found else i18n.text("No evidence")
        self.info.setText(
            i18n.text(
                "{0} · {1} s · Save the observation before switching exercises."
            ).format(f"{result}", f"{self.duration_ms / 1000:.2f}")
        )
        if not QApplication.activeModalWidget():
            self.show()
            self.raise_()
        else:
            self.host.status.setText(
                i18n.text(
                    "Time recorded · Close the dialog and press F2 to record your conclusion."
                )
            )

    def record(self):
        note = self.notes.toPlainText().strip()
        if not note or (self.proof_ms is not None and not self.outcome.currentIndex()):
            self.info.setText(
                i18n.text(
                    "Describe the result and qualify the conclusion if evidence has been reported."
                )
            )
            return
        index = self.picker.currentIndex()
        report = {
            "schema": 1,
            "version": __version__,
            "platform": sys.platform,
            "exercise": index + 1,
            "guide_seen": index in self.seen,
            "elapsed_ms": self.duration_ms,
            "proof_ms": self.proof_ms,
            "outcome": ("no_proof", "correct", "error", "uncertain")[
                self.outcome.currentIndex()
            ],
            "observation": note,
        }
        target = self.host.cache / "pilot-tests" / f"{uuid4().hex}.json"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with atomic_text(target) as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
        except OSError as exc:
            self.info.setText(i18n.text("Writing failure · {0}").format(exc))
            return
        self.reset()
        self.info.setText(i18n.text("Record saved · {0}").format(f"{target}"))

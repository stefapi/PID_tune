"""Small guided protocol for recording independent calibration pairs."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QSpinBox,
    QTabBar,
    QVBoxLayout,
)

from ..advisor import personal
from ..advisor.multivol import recorded_step
from ..storage.profiles import live_flights
from .analysis_dialog import AnalysisDialog, Worker
from .before_after import ERRORS, number
from .gesture_check import GestureCheck
from .maneuvers import table
from .navigation import caption
from .repeatability import Balance
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES

LABELS = ("Répétition A/A", "Calibration A/B", "Validation A/B")
GUIDE = (
    "Mesurez la variabilité naturelle. Choisissez deux vols avec les réglages de référence et des arrêts comparables.",
    "Choisissez un nouveau vol A à réglages constants et un vol B où seul le paramètre étudié change.",
    "Sur deux nouveaux fichiers, comparez A à la référence et B à la valeur déjà testée. Gardez les mêmes conditions de vol.",
)


class Personal(AnalysisDialog):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.cache = view.host.cache
        self.session = view.session
        self.axis = view.axis.currentData()
        row = view.rows[view.grid.currentRow()]
        self.setting = row.key
        self.worker = None
        self.setWindowTitle("Calibration personnelle")
        self.resize(1050, 650)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        layout.addWidget(caption("RÉGLAGES   /   CALIBRATION PERSONNELLE", "step"))
        scope = (
            "Trois axes" if self.setting in personal.STAGES else AXIS_NAMES[self.axis]
        )
        self.scope = caption(f"{row.label} · {scope} · {row.current}", "cardTitle")
        layout.addWidget(self.scope)
        layout.addWidget(
            paragraph(
                f"Référence · {self.session['file']} · Session {self.session['index']}   —   Ce fichier reste hors des essais."
            )
        )
        self.mode = QTabBar()
        for title in LABELS:
            self.mode.addTab(title)
        layout.addWidget(self.mode)
        self.guide = paragraph("")
        self.guide.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.guide)
        self.pickers = []
        line = QHBoxLayout()
        for title in ("Vol A", "Second vol"):
            box = QComboBox()
            box.setAccessibleName(title)
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            box.currentIndexChanged.connect(self.check)
            col = QVBoxLayout()
            col.addWidget(caption(title, "muted"))
            col.addWidget(box)
            line.addLayout(col, 1)
            self.pickers.append(box)
        self.minimum = QSpinBox()
        self.minimum.setRange(1, 1000)
        self.minimum.setValue(5)
        self.minimum.setAccessibleName("Minimum de gestes appariés par axe")
        self.minimum.valueChanged.connect(self.check)
        col = QVBoxLayout()
        col.addWidget(caption("Gestes min. / axe", "muted"))
        col.addWidget(self.minimum)
        line.addLayout(col)
        layout.addLayout(line)
        self.message = paragraph("")
        layout.addWidget(self.message)
        self.progress = caption("", "entryTitle")
        self.progress.setWordWrap(True)
        layout.addWidget(self.progress)
        self.grid = table(
            [
                "Paire · Valeur B",
                "Axe",
                "Gestes",
                "Rebond °/s",
                "Erreur °/s",
                "Puissance D",
                "Marge pts",
            ]
        )
        self.grid.setShowGrid(False)
        self.grid.setAccessibleName("Écarts des paires enregistrées")
        self.grid.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.grid.verticalHeader().setDefaultSectionSize(42)
        layout.addWidget(self.grid, 1)
        layout.addWidget(
            paragraph(
                "Écarts du second vol par rapport au premier. Le seuil de gestes est fixé au premier enregistrement. Chaque fichier ne sert qu’une fois. Ces mesures locales ne valident aucune cible PID ou filtre."
            )
        )
        actions = QHBoxLayout()
        self.manage = QPushButton("Mes drones")
        self.manage.clicked.connect(lambda: self.done(2))
        actions.addWidget(self.manage)
        self.balance = QPushButton("Bilan de calibration")
        self.balance.clicked.connect(self.show_balance)
        actions.addWidget(self.balance)
        actions.addStretch()
        self.preview = QPushButton("Vérifier les gestes")
        self.preview.setEnabled(False)
        self.preview.clicked.connect(self.show_preview)
        actions.addWidget(self.preview)
        self.run = QPushButton("Analyser et enregistrer la paire")
        self.run.setObjectName("primary")
        self.run.setStyleSheet(
            "QPushButton:disabled {background:#202c40; color:#98a8bf; border:1px solid #344057}"
        )
        self.run.clicked.connect(self.start)
        actions.addWidget(self.run)
        self.close_button = QPushButton("Fermer")
        self.close_button.clicked.connect(self.reject)
        actions.addWidget(self.close_button)
        layout.addLayout(actions)
        self.mode.currentChanged.connect(self.check)
        self.reload()

    def show_preview(self):
        self.check()
        if not self.preview.isEnabled():
            return
        dialog = GestureCheck(self)
        dialog.worker.start()
        try:
            dialog.exec()
        finally:
            dialog.worker.requestInterruption()
            dialog.worker.wait()
            dialog.deleteLater()

    def show_balance(self):
        dialog = Balance(self)
        if dialog.exec() and dialog.selection:
            role, keys = dialog.selection
            indices = {f.key: i for i, f in enumerate(self.flights)}
            self.mode.setCurrentIndex(personal.ROLES.index(role))
            for picker, key in zip(self.pickers, keys, strict=True):
                picker.setCurrentIndex(indices[key])
            self.check()
        dialog.deleteLater()

    def reload(self):
        self.preview.setEnabled(False)
        self.balance.setEnabled(False)
        self.book = None
        try:
            self.book = personal.read_book(
                self.cache, self.session, self.setting, self.axis
            )
            live = live_flights(self.cache, self.view.host.before_after.flights)
        except ERRORS as exc:
            self.run.setEnabled(False)
            self.mode.setEnabled(False)
            self.guide.setText(str(exc))
            self.message.setText(
                "Ouvrez Mes drones pour vérifier les associations, puis revenez dans Calibration personnelle."
            )
            return
        self.balance.setEnabled(True)
        self.imported = live
        book = self.book
        self.flights = [
            f for f in live if f.uid == book.reference.uid and f.key[0] not in book.used
        ]
        for i, box in enumerate(self.pickers):
            with QSignalBlocker(box):
                box.clear()
                box.setPlaceholderText("Importer un autre vol")
                for f in self.flights:
                    step = recorded_step(book.reference, f, book.key)
                    value = step.value if step.value is not None else "—"
                    box.addItem(f"{f.log['file']} · {f.log['index']}   /   {value}")
                box.setCurrentIndex(i if i < len(self.flights) else -1)
        if book.minimum:
            self.minimum.setValue(book.minimum)
        self.minimum.setEnabled(not book.minimum)
        self.mode.setEnabled(True)
        cal = book.values("calibration")
        pending = cal - book.values("validation")
        for i, role in enumerate(personal.ROLES):
            count = sum(e["role"] == role for e in book.entries)
            self.mode.setTabText(i, f"{i + 1}   {LABELS[i]} · {count}")
        self.mode.setCurrentIndex(
            0 if not book.values("repeat") else 2 if pending else 1
        )
        rows = []
        tips = []
        for e in book.entries:
            for axis, stats in e["results"].items():
                d = stats["deltas"]
                rows.append(
                    [
                        f"{LABELS[personal.ROLES.index(e['role'])]} · {e['value']}",
                        AXIS_NAMES[axis],
                        str(stats["count"]),
                        *(
                            number(d[k])
                            for k in (
                                "rebound",
                                "error_rms",
                                "d_power",
                                "margin_percent",
                            )
                        ),
                    ]
                )
                tips.append(
                    " → ".join(
                        f"{r['name']} · {r['index']} · {r['sha'][:8]}"
                        for r in e["files"]
                    )
                )
        fill(self.grid, rows)
        for i, tip in enumerate(tips):
            self.grid.item(i, 0).setToolTip(tip)
        if not book.values("repeat"):
            text = "Prochaine étape · Mesurer une répétition A/A"
        elif pending:
            text = "Valeurs à reproduire en validation · " + ", ".join(
                map(str, sorted(pending))
            )
        elif not cal:
            text = "Prochaine étape · Mesurer un changement isolé A/B"
        else:
            text = "Paires collectées · Ouvrez le bilan de calibration pour comparer les écarts"
        if book.stale:
            text += f" · {book.stale} paire(s) écartée(s) après modification du profil ou des exclusions"
        self.progress.setText(text)
        self.check()

    def check(self):
        self.preview.setEnabled(False)
        self.run.setEnabled(False)
        if not self.book or self.worker:
            return
        index = self.mode.currentIndex()
        self.guide.setText(GUIDE[index])
        self.role = personal.ROLES[index]
        if (
            recorded_step(
                self.book.reference, self.book.reference, self.book.key
            ).status
            != "repeat"
        ):
            self.message.setText(
                "Configuration de référence incomplète, réglage inactif ou filtre non modélisable. Vérifiez le journal et le profil."
            )
            return
        selected = [p.currentIndex() for p in self.pickers]
        if min(selected) < 0:
            self.message.setText(
                "Avec Ctrl+O, importez le journal de référence et deux autres fichiers du même profil. Sélectionnez de nouveau la référence dans Mes vols."
            )
            return
        self.pair = [self.flights[i] for i in selected]
        try:
            self.book.check(*self.pair, self.role, self.minimum.value())
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        self.message.setText(
            "Paire compatible avec les réglages enregistrés. Vérifiez que le matériel, les hélices et la batterie sont comparables."
        )
        self.preview.setEnabled(True)
        self.run.setEnabled(True)

    def start(self):
        self.check()
        if not self.run.isEnabled():
            return
        for widget in (
            *self.pickers,
            self.minimum,
            self.mode,
            self.run,
            self.preview,
            self.manage,
            self.balance,
        ):
            widget.setEnabled(False)
        self.message.setText("Appariement des arrêts et contrôle des marges moteur…")
        self.close_button.setText("Annuler")
        self.worker = Worker(
            self,
            personal.measure,
            self.cache,
            self.book,
            [f.log for f in self.pair],
            self.role,
            self.minimum.value(),
        )
        self.worker.finished.connect(self.finish)
        self.worker.start()

    def finish(self):
        job = self.worker
        self.worker = None
        job.deleteLater()
        if not self.close_button.isEnabled():
            self.reject()
            return
        self.close_button.setText("Fermer")
        for widget in (*self.pickers, self.mode, self.manage, self.balance):
            widget.setEnabled(True)
        self.minimum.setEnabled(not self.book.minimum)
        self.check()
        if not job.result:
            self.message.setText(job.error or "Analyse interrompue.")
            return
        try:
            personal.save(self.cache, self.book, job.result)
        except ERRORS as exc:
            self.message.setText(str(exc))
            return
        self.reload()


def show_calibration(view):
    dialog = Personal(view)
    try:
        if dialog.exec() == 2:
            view.host.open_profiles()
    finally:
        if dialog.worker:
            dialog.worker.requestInterruption()
            dialog.worker.wait()
        dialog.deleteLater()

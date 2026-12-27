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
        "Retrouver un rebond",
        "Sur A, retrouvez un arrêt de roulis avec rebond candidat. Montrez un témoin et revenez au geste source dans les courbes. Comment distinguer une nouvelle commande d’un rebond ?",
        (
            "Ouvrez A et laissez le tableau de bord détecter les gestes. Cliquez sur les arrêts en roulis pour sélectionner un rebond candidat.",
            "Dans Événements, relevez la trame du retour au neutre. Ouvrez Mesures puis Trouver un geste similaire… sur ce vol.",
            "Vérifiez la consigne et les gaz avant l’arrêt. Dans Comparer A/B…, confrontez ensuite les gyros. Sans témoin, examinez Voir les refus ou essayez un autre arrêt.",
            "Fermez les dialogues. Sur la ligne source, cliquez sur Ouvrir dans Courbes. Inspectez la consigne après le retour et le gyro autour du curseur.",
        ),
        "Sur A sans exclusions, 3 rebonds candidats parmi 8 arrêts complets en roulis. Une nouvelle consigne peut interrompre l’observation. Un rebond seul ne démontre aucun défaut de PID.",
    ),
    Exercise(
        "Relier un bruit au régime",
        "Sur A, repérez une plage bruyante en roulis. Montrez une raie qui suit le moteur 1 et retrouvez une fenêtre source. Quel filtre est documenté ?",
        (
            "Dans Courbes (Alt+2), choisissez Vol entier. Dans Filtres et bruit (Alt+4), sélectionnez Roulis · Gyro avant filtrage puis Analyser cette plage.",
            "Dans le spectrogramme, repérez une zone intense. Ouvrez Gaz, RPM et pics… puis Régime mécanique et moteur 1. Comparez les pistes H1 à H3 à la carte.",
            "Sélectionnez une cellule occupée puis Source et Ouvrir dans Courbes. Le gris indique une absence de données. Recadrez autour du pic et relancez l’analyse pour limiter la plage.",
            "Consultez Gyro avant / après… puis Chaîne de filtrage… pour distinguer la mesure globale des étages déclarés.",
        ),
        "Sur le vol entier, la piste proche de H1 va d’environ 124 à 597 Hz. LPF 2 gyro est un PT1 à 800 Hz. Une coïncidence de fréquence ne prouve aucune panne. La sélection entière inclut les passages CHIRP.",
    ),
    Exercise(
        "Comparer deux vols et exporter",
        "Comparez A et B en roulis sur des conditions communes. Montrez la configuration, les spectres et les réponses disponibles. Exportez les données d’une plage et expliquez son origine.",
        (
            "Importez A et B ensemble. Dans une bibliothèque de test uniquement, créez un profil AOS exercice dans Drones… et confirmez l’association de chaque vol. L’identité physique reste une hypothèse.",
            "Dans Comparer… (Alt+8), cochez les deux vols, prenez A pour référence et ouvrez Réglages… Vérifiez les valeurs absentes et la cadence.",
            "Choisissez roulis, vols entiers et 20–500 Hz. Lancez Comparer. Vérifiez les classes de gaz communes et la bande où les réponses sont exploitables. Relevez les refus.",
            "Fermez la comparaison. Sélectionnez A puis Courbes. Cadrez la plage en secondes relatives et durée en ms. Choisissez les canaux puis Exporter CSV… Vérifiez les colonnes de temps natif et relatif en µs.",
        ),
        "84 composantes identiques, aucune modifiée et une indisponible sur cette paire. Le CSV contient les trames de la vue choisie. Une différence de suivi ne peut pas être attribuée à un réglage inchangé.",
    ),
    Exercise(
        "Vérifier un conseil avant et après",
        "Sur A, identifiez les limites du contrôle de rebond en roulis. Figez la référence puis examinez B. Montrez le changement de pic inverse et une contrepartie. Que peut-on conclure sur P ?",
        (
            "Dans une bibliothèque de test, rattachez A et B au même profil d’exercice avant de figer A. Aucune modification du drone n’est nécessaire.",
            "Sur A, ouvrez les preuves Advisor (Alt+7). Sélectionnez Rebond candidat en roulis. Lisez les blocages et les contre-exemples. Vérifiez les Courbes source.",
            "Ouvrez Avant/après… depuis le contrôle ou Comparer… Choisissez A, Rebond candidat, roulis, rollPID.P et une baisse du pic inverse. Figer la référence A enregistre les preuves.",
            "Dans Fiches…, choisissez B puis Évaluer B. Vérifiez Réglages figés… et comparez la cible et l’erreur RMS après arrêt. Ouvrez les preuves des deux vols.",
        ),
        "Pour les trames 460058 et 583605 sans exclusions, le pic inverse passe de 109,50 à 3,40 °/s et l’erreur RMS de 32,22 à 6,60 °/s. P reste à 33. Cette comparaison ne justifie aucune direction de réglage.",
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
        self.setWindowTitle("Guide hors ligne · PID Tune")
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
        self.examples = QPushButton("Ouvrir les deux exemples AOS Mini…")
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
                "Conclusion à qualifier",
                "Interprétation correcte",
                "Erreur d’interprétation",
                "Conclusion incertaine",
            ]
        )
        form.addWidget(self.outcome)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText(
            "Preuve montrée, interprétation ou blocage observé. Ne saisissez aucune donnée personnelle."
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
        self.help_button = QPushButton("Voir le pas-à-pas")
        self.help_button.clicked.connect(self.reveal)
        self.begin = QPushButton("Chronométrer")
        self.begin.clicked.connect(self.start)
        self.stop = QPushButton("Sans preuve")
        self.stop.clicked.connect(lambda: self.finish(False))
        self.save = QPushButton("Enregistrer localement")
        self.save.clicked.connect(self.record)
        self.discard = QPushButton("Effacer le relevé")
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
            f"A · {EXAMPLES[0]}\nB · {EXAMPLES[1]}\n\n"
            "Ces journaux sont disponibles dans data/blackbox/chirp du projet. Utilisez une bibliothèque de test pour les associations et les fiches.\n\n"
            "En autonomie, consultez le pas-à-pas. Pour un essai observé, ouvrez les vols avant de chronométrer. Appuyez sur F8 dès que la preuve demandée est visible, même dans un dialogue. Revenez au guide avec F2 pour consigner la conclusion ou terminer sans preuve."
        )
        self.brief.setText(EXERCISES[self.picker.currentIndex()].task)
        self.examples.setToolTip("A · " + EXAMPLES[0] + "\nB · " + EXAMPLES[1])
        self.info.setText(
            "Aucun envoi. Seul un enregistrement explicite conserve le relevé."
        )

    def reveal(self):
        index = self.picker.currentIndex()
        self.seen.add(index)
        exercise = EXERCISES[index]
        self.instructions.setHtml(
            "".join(
                f"<p><b>{i}.</b> {step}</p>" for i, step in enumerate(exercise.steps, 1)
            )
            + f"<h3>Points de contrôle</h3>{exercise.check}"
        )
        self.help_button.setEnabled(False)
        self.info.setText(
            "Chronomètre actif · F8 à la preuve · aide consultée"
            if self.start_ns is not None
            else "Le relevé signalera la consultation du guide pour cet exercice."
        )

    def open_examples(self):
        if self.host.worker:
            self.info.setText("Attendez la fin de l’import en cours.")
            return
        folder = example_folder()
        paths = example_paths(folder)
        if not paths:
            chosen = QFileDialog.getExistingDirectory(
                self, "Dossier contenant les deux exemples AOS Mini"
            )
            if not chosen:
                return
            paths = example_paths(Path(chosen))
        if not paths:
            self.info.setText(
                "Les deux fichiers A et B sont nécessaires. Le lot actuel est conservé."
            )
            return
        self.host.load(paths)
        self.hide()

    def start(self):
        if self.host.worker:
            self.info.setText("Attendez la fin de l’import avant le départ.")
            return
        self.picker.setEnabled(False)
        self.proof_ms = None
        self.examples.hide()
        self.begin.hide()
        self.stop.show()
        self.info.setText(
            "Chronomètre actif · F8 à la première preuve ou Sans preuve en cas de blocage."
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
        result = "Preuve signalée" if found else "Sans preuve"
        self.info.setText(
            f"{result} · {self.duration_ms / 1000:.2f} s · Consignez l’observation avant de changer de parcours."
        )
        if not QApplication.activeModalWidget():
            self.show()
            self.raise_()
        else:
            self.host.status.setText(
                "Temps relevé · Après fermeture du dialogue, F2 pour consigner la conclusion."
            )

    def record(self):
        note = self.notes.toPlainText().strip()
        if not note or (self.proof_ms is not None and not self.outcome.currentIndex()):
            self.info.setText(
                "Décrivez le résultat et qualifiez la conclusion si une preuve a été signalée."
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
            self.info.setText(f"Échec de l’écriture · {exc}")
            return
        self.reset()
        self.info.setText(f"Relevé enregistré · {target}")

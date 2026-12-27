"""Inspect experimental findings and their original measurements."""

import hashlib
import json
import sqlite3

import numpy as np
from PySide6.QtCore import QSettings, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..analysis.diagnostics import analyze_session, refresh_rpm
from ..analysis.events import PROFILE
from ..analysis.navigation import Selection
from ..analysis.witness_ranking import rank
from ..analysis.witnesses import load, refresh_motor_inputs
from ..blackbox.settings import AXES
from ..storage.annotations import Identity, history, pair_exclusions
from .events import MESSAGES, NAMES, STATES, EventWorker, show_witnesses
from .filtering import FilterDialog
from .maneuvers import table
from .regimes import RegimeDialog
from .response import label
from .stop_response import ResponseDialog, fill

FAMILIES = {
    "control": "Contrôle",
    "filter": "Filtrage",
    "mechanical": "Mécanique",
    "authority": "Autorité",
    "throttle": "Gaz",
}
RULES = {
    "full": "Arrêt complet",
    "partial": "Arrêt partiel",
    "reverse": "Inversion tardive",
    "delay": "Retard apparent",
    "attenuation": "Faible atténuation",
    "rise": "Reprise · 20–90 Hz",
    "fall": "Baisse · 20–90 Hz",
    "h0": "Pic fixe",
    **{f"h{i}": f"Harmonique {i}" for i in range(1, 4)},
}
CONTEXT = {
    "control": "Commande simultanée, manque de marge ou dynamique de boucle ? Vérifier la consigne et les termes PID. Une réponse partielle s’arrête à la première interruption.",
    "authority": "Une borne approchée peut venir du mélange ou de la demande du pilote. Comparer les moteurs, leur régime et la tension avant de conclure à une perte d’autorité.",
    "filter": "La cadence et le décalage des voies peuvent influencer le transfert apparent. Vérifier la cohérence et les filtres configurés. La fenêtre repérée contribue à la moyenne.",
    "mechanical": "Résonance, excitation moteur ou régimes voisins ? Comparer les axes et les moteurs. Le taux décrit la piste la mieux couverte, sans identifier de moteur défectueux.",
    "throttle": "Épisode compatible avec du propwash. Une manœuvre simultanée ou une vibration peut aussi l’expliquer. Comparer les trois axes au fond hors variation, sans appariement de régime.",
}


def reviewed_session(cache, session, cancelled):
    blocked = {k for k, v in history(cache, session).items() if v[0].blocked}
    report = analyze_session(
        cache,
        session,
        cancelled,
        eligible=lambda method, event: Identity.of(method, event) not in blocked,
    )
    needs_pool = any(
        p.event and p.event.kind == "stop" for card in report.cards for p in card.proofs
    )
    pool = (
        load(cache, session, cancelled)
        if needs_pool and session.get("sha256")
        else None
    )
    return report, pool


class DiagnosticsPanel(QWidget):
    select_session = Signal(object)
    open_proof = Signal(object)
    pairs_changed = Signal()
    finished = Signal()
    open_explorer = Signal()

    def __init__(self, explorer):
        super().__init__()
        self.explorer = explorer
        self.sessions = []
        self.pool = None
        self.pairs_changed.connect(self.update_witness)
        self.dirty = False
        self.worker = None
        self.settings = QSettings(
            str(explorer.cache / "diagnostics.ini"), QSettings.Format.IniFormat
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.expert = QWidget()
        outer.addWidget(self.expert)
        layout = QVBoxLayout(self.expert)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.scan = QPushButton("Analyser la session")
        self.scan.clicked.connect(self.start)
        top.addWidget(self.scan)
        self.status = label()
        top.addWidget(self.status, 1)
        self.advisor = QPushButton("Preuves Advisor…")
        self.advisor.clicked.connect(self.show_advisor)
        top.addWidget(self.advisor)
        self.cover = QPushButton("Couverture…")
        self.cover.clicked.connect(self.coverage)
        top.addWidget(self.cover)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.filters = {}
        for key, title, choices in (
            ("family", "Famille", FAMILIES),
            ("axis", "Axe", {a: NAMES[a] for a in AXES}),
            (
                "regime",
                "Régime",
                {
                    **STATES,
                    "gas": "Gaz",
                    "rpm": "RPM",
                    "mixed": "Tous régimes",
                },
            ),
            ("severity", "Sévérité", {"isolated": "Isolée", "repeated": "Multiple"}),
            ("confidence", "Confiance", {"limited": "Limitée", "measured": "Mesurée"}),
        ):
            box = QComboBox()
            box.addItem(title)
            for value, name in choices.items():
                box.addItem(name, value)
            box.currentIndexChanged.connect(self.refresh)
            row.addWidget(box, 1)
            self.filters[key] = box
        self.hidden = QCheckBox("Inclure masqués")
        self.hidden.toggled.connect(self.refresh)
        row.addWidget(self.hidden)
        self.grid = table(
            [
                "Famille",
                "Axe",
                "Phénomène",
                "Régime",
                "Cas / testés",
                "Amplitude",
                "Sévérité",
                "Confiance",
                "État",
            ]
        )
        self.grid.currentCellChanged.connect(self.select)
        layout.addWidget(self.grid, 1)
        self.detail = label()
        layout.addWidget(self.detail)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.proofs = QComboBox()
        self.proofs.currentIndexChanged.connect(self.update_witness)
        self.proofs.currentTextChanged.connect(self.proofs.setToolTip)
        self.proofs.setMinimumContentsLength(12)
        self.proofs.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        row.addWidget(self.proofs, 1)
        self.similar = QPushButton("Gestes témoins…")
        self.similar.clicked.connect(self.find_similar)
        row.addWidget(self.similar)
        self.measure = QPushButton("Mesures…")
        self.measure.clicked.connect(self.inspect)
        row.addWidget(self.measure)
        self.jump = QPushButton("Courbes")
        self.jump.clicked.connect(self.navigate)
        row.addWidget(self.jump)
        self.witness_status = label()
        layout.addWidget(self.witness_status)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.note = QLineEdit()
        self.note.setPlaceholderText("Note locale sur le constat")
        row.addWidget(self.note, 1)
        self.save = QPushButton("Enregistrer")
        self.save.clicked.connect(self.annotate)
        row.addWidget(self.save)
        self.toggle = QPushButton("Masquer")
        self.toggle.clicked.connect(lambda: self.annotate(True))
        row.addWidget(self.toggle)
        self.bind()

    def invalidate(self):
        self.dirty = self.worker is not None or self.result is not None
        self.pool = None
        self.result = None
        self.refresh()
        if self.worker:
            self.worker.requestInterruption()
        elif self.dirty:
            self.start()

    def poles_changed(self):
        if self.worker:
            self.pending_rpm = True
            return
        if not self.result:
            return
        previous = self.result
        previous_pool = self.pool
        view = self.explorer.rpm_session
        poles = view.get("rpm_poles") or view["parameters"].get("motor_poles", {}).get(
            "value"
        )

        def update(cache, session, cancelled):
            report = refresh_rpm(previous, poles, cancelled)
            pool = (
                refresh_motor_inputs(cache, previous_pool, view, cancelled)
                if previous_pool
                else None
            )
            return report, pool

        self.result = self.pool = None
        self.worker = EventWorker(self.explorer, update)
        self.worker.finished.connect(self.complete)
        self.refresh()
        self.status.setText("Actualisation des diagnostics mécaniques et des témoins…")
        self.worker.start()

    def bind(self):
        self.pending_rpm = False
        self.dirty = False
        if self.worker:
            self.worker.requestInterruption()
        self.pool = None
        self.result = None
        s = self.explorer.session
        if s:
            profile = hashlib.sha256(
                json.dumps(s["parameters"], sort_keys=True).encode()
            ).hexdigest()
            self.prefix = f"{s.get('sha256') or s['arrow']}/{s['offset']}/{profile}/"
        for box in self.filters.values():
            box.setCurrentIndex(0)
        self.hidden.setChecked(False)
        self.refresh()

    def start(self):
        if not self.worker and self.explorer.session:
            self.dirty = self.pending_rpm = False
            self.worker = EventWorker(self.explorer, reviewed_session)
            self.worker.finished.connect(self.complete)
            self.worker.start()
            self.scan.setEnabled(False)
            self.advisor.setEnabled(False)
            self.status.setText("Analyse Acro libre en cours…")

    def complete(self):
        job = self.worker
        self.worker = None
        if self.dirty and job.session is self.explorer.session:
            job.deleteLater()
            self.start()
            return
        if job.session is self.explorer.session:
            self.result, self.pool = job.result or (None, None)
            if self.pending_rpm and self.result:
                self.pending_rpm = False
                job.deleteLater()
                self.poles_changed()
                return
        self.refresh()
        if job.session is self.explorer.session and job.error:
            self.status.setText(job.error)
        job.deleteLater()
        self.finished.emit()

    def masked(self, c):
        return self.settings.value(self.prefix + c.key + "/hidden", False, type=bool)

    def annotate(self, toggle=False):
        key = self.prefix + self.card.key
        self.settings.setValue(key + "/note", self.note.text().strip())
        if toggle:
            self.settings.setValue(key + "/hidden", not self.masked(self.card))
        self.settings.sync()
        self.refresh()
        if self.settings.status() != QSettings.Status.NoError:
            self.status.setText("Impossible d’enregistrer les annotations locales.")

    def refresh(self):
        previous = self.grid.currentRow()
        self.grid.setRowCount(0)
        self.rows = []
        self.select(-1)
        self.scan.setEnabled(not self.worker and bool(self.explorer.session))
        self.advisor.setEnabled(
            not self.worker and bool(self.explorer.session.get("sha256"))
        )
        self.cover.setEnabled(bool(self.result))
        self.status.setText("Profil expérimental · Acro libre uniquement")
        if not self.result:
            return
        lines = []
        for c in self.result.cards:
            if self.masked(c) and not self.hidden.isChecked():
                continue
            labels = {}
            for name, box in self.filters.items():
                value = getattr(c, name)
                if box.currentData() and box.currentData() != value:
                    break
                labels[name] = box.itemText(box.findData(value))
            else:
                self.rows.append(c)
                state = (
                    "Masqué"
                    if self.masked(c)
                    else "Annoté"
                    if self.settings.value(self.prefix + c.key + "/note")
                    else "À examiner"
                )
                peak = (min if c.rule == "attenuation" else max)(
                    p.magnitude for p in c.proofs
                )
                if c.family == "mechanical":
                    peak = c.proofs[0].magnitude
                lines.append(
                    [
                        FAMILIES[c.family],
                        NAMES[c.axis],
                        RULES[c.rule],
                        labels["regime"],
                        f"{c.count} / {c.eligible}",
                        f"{peak:.2f} {c.unit}",
                        labels["severity"],
                        labels["confidence"],
                        state,
                    ]
                )
        fill(self.grid, lines)
        if lines:
            self.grid.selectRow(max(0, min(previous, len(lines) - 1)))
        self.status.setText(
            f"{len(lines)} / {len(self.result.cards)} constats · à examiner · seuils expérimentaux"
            if self.result.cards
            else "Aucun constat · vérifier les données évaluables dans Couverture."
        )

    def select(self, row, *_):
        self.proofs.clear()
        self.update_witness()
        self.note.clear()
        self.detail.clear()
        for widget in (
            self.note,
            self.save,
            self.toggle,
            self.jump,
            self.measure,
            self.proofs,
        ):
            widget.setEnabled(row >= 0)
        if row < 0:
            return
        c = self.card = self.rows[row]
        self.note.setText(self.settings.value(self.prefix + c.key + "/note", ""))
        self.toggle.setText("Réafficher" if self.masked(c) else "Masquer")
        self.measure.setEnabled(c.rule != "reverse")
        unit = {"mechanical": "classes", "filter": "raies"}.get(c.family, "gestes")
        quality = "Mesure directe sur données qualifiées"
        if c.limited:
            quality = {
                "filter": "Moins de trois raies retenues",
                "mechanical": "Association spectrale indirecte",
                "throttle": "Fond sans témoin de même régime",
            }.get(c.family, "Réponse, contexte ou gaz incomplets")
        amplitude = (
            "relief de la piste principale"
            if c.family == "mechanical"
            else "amplitude extrême"
        )
        self.detail.setText(
            f"{RULES[c.rule]} · {c.count}/{c.eligible} {unit} · {amplitude} et multiplicité, sévérité non calibrée. {quality}.\n"
            + CONTEXT[c.family]
        )
        for p in c.proofs:
            t = (p.at_us - self.explorer.session["first_us"]) / 1e6
            self.proofs.addItem(f"{t:.3f} s · {p.detail}")

    def update_witness(self):
        self.similar.setEnabled(False)
        self.witness_status.clear()
        index = self.proofs.currentIndex()
        if index < 0 or not self.result:
            return
        event = self.card.proofs[index].event
        if not event or event.kind != "stop":
            self.witness_status.setText(
                "Aucun témoin · recherche réservée aux arrêts Acro."
            )
            return
        key = Identity.of(PROFILE, event)
        origin = (
            next((s for s in self.pool.stops if s.identity == key), None)
            if self.pool
            else None
        )
        if not origin or origin.blocked:
            self.witness_status.setText(
                "Témoin indisponible · arrêt source non identifié ou exclu."
            )
            return
        self.similar.setEnabled(True)
        try:
            matches = rank(
                origin,
                [self.pool],
                excluded=pair_exclusions(self.explorer.cache, origin),
            ).matches
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.witness_status.setText(f"Témoins indisponibles · {exc}")
            return
        if matches:
            best = matches[0].comparison.candidate
            t = (best.identity.at_us - self.explorer.session["first_us"]) / 1e6
            text = f"Témoins admissibles dans cette session · {len(matches)} · plus proche à {t:.3f} s"
        else:
            text = "Aucun témoin admissible dans cette session · voir les refus ou élargir la recherche."
        self.witness_status.setText(text)

    def find_similar(self):
        show_witnesses(self, self.card.proofs[self.proofs.currentIndex()].event)

    def show_advisor(
        self, checked=False, *, prepared=None, focus=None, selected=False, passage=None
    ):
        from .advisor import AdvisorDialog

        dialog = AdvisorDialog(self, prepared, focus, selected)
        if passage and focus and passage in focus["passage_ids"]:
            dialog.sources.setCurrentIndex(focus["passage_ids"].index(passage))
        if dialog.exec() and dialog.target and dialog.session is self.explorer.session:
            self.open_explorer.emit()
            self.explorer.restore(dialog.target)
        dialog.deleteLater()

    def coverage(self):
        d = QDialog(self)
        d.setWindowTitle("Couverture · Acro libre")
        d.resize(980, 380)
        layout = QVBoxLayout(d)
        status = label()
        status.setText(
            MESSAGES.get(
                self.result.event_status,
                "Les effectifs incluent les cas sans détection.",
            )
        )
        layout.addWidget(status)
        grid = table(["Famille", *(NAMES[a] for a in AXES)])
        fill(
            grid,
            [
                [title, *(self.result.coverage[f, a] for a in AXES)]
                for f, title in FAMILIES.items()
            ],
        )
        grid.resizeRowsToContents()
        layout.addWidget(grid)
        d.exec()
        d.deleteLater()

    def inspect(self):
        c = self.card
        p = c.proofs[self.proofs.currentIndex()]
        session = self.explorer.session
        if p.event:
            d = ResponseDialog(self, p.event, NAMES)
        else:
            spec = self.result.spectra[c.axis]
            if c.family == "filter":
                d = FilterDialog(
                    self,
                    spec.windows,
                    spec.pair,
                    session,
                    AXES.index(c.axis),
                    (session["first_us"], session["last_us"]),
                )
                d.bin.setValue(p.column)
                d.source.setValue(int(np.flatnonzero(spec.pair.rows == p.row)[0]) + 1)
            else:
                d = RegimeDialog(
                    self,
                    spec.windows,
                    spec.conditions,
                    "Acro libre · " + spec.source,
                    "°/s",
                    None,
                    origin=self.explorer.rpm_session.get("rpm_origin", "journal"),
                )
                if p.motor:
                    d.mode.setCurrentIndex(1)
                    d.motor.setCurrentIndex(d.motor.findData(p.motor))
                d.select(p.group, p.column)
        if d.exec() and session is self.explorer.session:
            if p.event:
                self.navigate(
                    extra=(d.motor.currentData(),) if p.event.response else ()
                )
            elif d.target:
                self.navigate(
                    row=d.target[0], extra=d.target[2] if len(d.target) > 2 else ()
                )
        d.deleteLater()

    def navigate(self, *_, row=None, extra=()):
        self.open_explorer.emit()
        data = self.explorer.plot.traces
        if data is None:
            return
        c = self.card
        i = AXES.index(c.axis)
        p = c.proofs[self.proofs.currentIndex()]
        a, b, k = p.first, p.stop, p.anchor
        names = [f"setpoint[{i}]", f"gyroADC[{i}]", "setpoint[3]"]
        if p.event is None:
            spec = self.result.spectra[c.axis]
            n = spec.windows
            if row is not None:
                a = int(n.starts[row])
                b, k = a + n.size, a + n.size // 2
            names.extend([spec.source, p.motor])
        elif c.family == "authority":
            contact = max(
                p.event.response.contacts, key=lambda t: t.end_ms - t.start_ms
            )
            names.extend(
                [
                    "motorMargin",
                    contact.motor,
                    "eRPM" + contact.motor[contact.motor.index("[") :],
                    "vbatLatest",
                ]
            )
        elif c.family == "throttle" or "transverse" in p.detail:
            names.extend(
                f"{field}[{j}]" for j in range(3) for field in ("setpoint", "gyroADC")
            )
        else:
            names.extend(f"axis{term}[{i}]" for term in "PIDF")
            names.append(f"error[{i}]")
        channels = tuple(dict.fromkeys(name for name in (*extra, *names) if name))[:8]
        self.explorer.restore(
            Selection(
                int(data.x[a]), int(data.x[b - 1]) + 1, (k,), i, "Diagnostic", channels
            ).encode(data)
        )

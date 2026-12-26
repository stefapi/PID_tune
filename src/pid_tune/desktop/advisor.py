"""Inspect a fresh session snapshot. Visibility is independent of evidence."""

import sqlite3

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
)

from ..advisor import inspect_session
from ..storage.annotations import exclude_pair
from .events import NAMES, EventWorker
from .maneuvers import table
from .paired_stops import PairDialog
from .response import label
from .stop_response import fill

RULE_NAMES = {
    "pid.stop": "Rebond candidat",
    "motors.low": "Moteurs à gaz bas",
    "notches.rpm": "Harmonique moteur",
    "filters.gyro": "Retard gyro",
    "filters.attenuation": "Atténuation gyro",
    "transients.relax": "Reprise des gaz",
    "feedforward.attack": "Avance en attaque",
    "yaw.feel": "Ressenti du lacet",
}
STATES = {
    "review": "À examiner",
    "insufficient": "Données insuffisantes",
    "no_deviation": "Sans écart observé",
}
ABSENT = {
    "no_source": "Aucun arrêt évaluable",
    "not_applicable": "Appariement réservé aux arrêts",
    "source_unavailable": "Arrêt source indisponible",
    "no_qualified_response": "Aucune réponse comparable parmi les cinq premiers candidats",
    "no_eligible_input": "Aucun témoin admissible dans cette session",
}


METRICS = {
    "prominence_db": "Relief",
    "width_hz": "Largeur",
    "contact_ms": "Contact",
    "margin_percent": "Marge",
    "delay_ms": "Retard",
    "coherence": "Cohérence",
    "frequency": "Fréquence",
    "attenuation_db": "Atténuation",
    "inverse_dps": "Pic inverse",
    "error_rms": "Erreur RMS",
    "f_peak": "Pic F",
    "attack_error": "Erreur en attaque",
    "i_delta": "Variation I",
    "gyro_power": "Puissance gyro",
    "rc_p95": "Intervalle RC P95",
}


REASONS = {
    "inspect_evidence": "Vérifier les preuves",
    "no_deviation_in_scope": "Aucun écart sur les cas évaluables",
    "unsupported_firmware": "Version de firmware hors périmètre",
    "unknown_firmware": "Version de firmware inconnue",
    "invalid_clock": "Horloge invalide",
    "no_free_flight": "Aucune plage Acro libre",
    "pilot_objective_required": "Objectif pilote requis en ligne de commande",
    "few_stops": "Trop peu d’arrêts complets",
    "no_low_stop_with_motors": "Aucun arrêt complet à gaz bas avec mesures moteur",
    "no_complete_stop": "Aucun arrêt complet",
    "missing_gyro_pair": "Paire de signaux gyro indisponible",
    "no_coherent_delay": "Retard non mesurable",
    "no_excited_coherent_bin": "Aucune raie suffisamment excitée et cohérente",
    "no_persistent_h1": "Aucune harmonique persistante",
    "missing_erpm": "Télémétrie moteur indisponible",
    "no_qualified_rise": "Aucune reprise qualifiée",
    "missing_i_term": "Terme I absent",
    "incomplete_i_term": "Terme I incomplet",
    "missing_tracking": "Suivi indisponible",
    "missing_rc_changes": "Variations RC insuffisantes",
    "missing_active_f_or_attack": "Avance ou front de commande indisponible",
    "no_active_f_at_attack": "Avance inactive sur le front",
}


def reason(code):
    state, _, field = code.partition(":")
    if field:
        title = {
            "disabled": "désactivé",
            "missing": "absent",
            "invalid": "invalide",
            "ambiguous": "ambigu",
            "zero": "nul",
        }.get(state, state)
        return f"Paramètre {field} {title}"
    return REASONS.get(code, code)


def measures(rows):
    return " · ".join(f"{METRICS[p['key']]} {p['value']:.3f} {p['unit']}" for p in rows)


class AdvisorDialog(QDialog):
    def __init__(self, panel, prepared=None, focus=None):
        super().__init__(panel)
        self.panel = panel
        self.explorer = panel.explorer
        self.session = self.explorer.session
        self.settings = panel.settings
        self.target = None
        self.resume = None
        self.worker = None
        self.setWindowTitle("Tuning Advisor · preuves des contrôles")
        self.resize(1040, 670)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.status = label()
        top.addWidget(self.status, 1)
        self.hidden = QCheckBox("Inclure masqués")
        self.hidden.toggled.connect(self.refresh)
        top.addWidget(self.hidden)
        self.check = QPushButton("Avant/après…")
        self.check.clicked.connect(self.open_check)
        top.addWidget(self.check)
        self.toggle = QPushButton("Masquer")
        self.toggle.clicked.connect(self.mask)
        top.addWidget(self.toggle)
        self.grid = table(
            ["Contrôle", "Axe", "État", "Cas / évaluables", "Contre-exemples¹"]
        )
        self.grid.currentCellChanged.connect(self.select)
        layout.addWidget(self.grid, 1)
        self.detail = label()
        layout.addWidget(self.detail)
        self.sources = QComboBox()
        self.sources.currentIndexChanged.connect(self.source_changed)
        self.witnesses = QComboBox()
        self.witnesses.currentIndexChanged.connect(self.witness_changed)
        for combo in (self.sources, self.witnesses):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            combo.currentTextChanged.connect(combo.setToolTip)
            layout.addWidget(combo)
        row = QHBoxLayout()
        layout.addLayout(row)
        for key, title, action in (
            (
                "open_source",
                "Courbes source",
                lambda: self.open_reference(self.sources),
            ),
            (
                "open_witness",
                "Courbes témoin",
                lambda: self.open_reference(self.witnesses),
            ),
            ("compare", "Comparer A/B…", self.compare_pair),
            ("exclude", "Écarter la paire", self.exclude_selected),
        ):
            button = QPushButton(title)
            button.clicked.connect(action)
            row.addWidget(button)
            setattr(self, key, button)
        note = label()
        note.setText(
            "¹ Liens vers un geste comparable sans le phénomène observé. Un geste peut servir plusieurs fois. Vérifications exploratoires en Acro libre, sans direction de réglage."
        )
        layout.addWidget(note)
        if prepared:
            self.present(prepared)
            if focus in self.rows:
                self.grid.selectRow(self.rows.index(focus))
        else:
            self.start()

    def present(self, prepared):
        self.report, self.stops = prepared
        self.rules = {r["rule_id"]: r for r in self.report["rules"]}
        self.refresh()

    def start(self):
        self.report = None
        self.refresh()
        self.status.setText("Calcul des preuves de la session…")
        self.worker = EventWorker(self.explorer, inspect_session)
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def complete(self):
        job = self.worker
        self.worker = None
        job.deleteLater()
        if self.session is not self.explorer.session:
            self.reject()
        elif job.result:
            self.present(job.result)
        else:
            self.status.setText(job.error or "Analyse indisponible")

    def done(self, result):
        if self.worker:
            self.worker.requestInterruption()
            self.worker.wait()
        super().done(result)

    def key(self, c):
        return f"{self.panel.prefix}advisor/{c['revision']}/hidden"

    def masked(self, c):
        return self.settings.value(self.key(c), False, type=bool)

    def mask(self):
        c = self.rows[self.grid.currentRow()]
        self.settings.setValue(self.key(c), not self.masked(c))
        self.settings.sync()
        self.refresh()
        if self.settings.status() != QSettings.Status.NoError:
            self.status.setText("Impossible de conserver le masquage.")

    def refresh(self):
        previous = self.grid.currentRow()
        self.grid.setRowCount(0)
        self.select(-1)
        self.rows = []
        if not self.report:
            return
        lines = []
        for c in self.report["cards"]:
            masked = self.masked(c)
            if masked and not self.hidden.isChecked():
                continue
            self.rows.append(c)
            ids = c["passage_ids"]
            links = [
                w["counterexample"]
                for k in ids
                for w in self.report["passages"][k]["witnesses"]
            ]
            lines.append(
                [
                    RULE_NAMES[c["rule_id"]],
                    NAMES[c["scope"]["axis"]],
                    "Masqué" if masked else STATES[c["status"]],
                    f"{c['count']} / {c['eligible']}",
                    str(sum(links)) if links else "Sans témoin" if ids else "—",
                ]
            )
        fill(self.grid, lines)
        if lines:
            self.grid.selectRow(max(0, min(previous, len(lines) - 1)))
            if self.resume:
                for i, c in enumerate(self.rows):
                    if self.resume in c["passage_ids"]:
                        self.grid.selectRow(i)
                        self.sources.setCurrentIndex(
                            c["passage_ids"].index(self.resume)
                        )
                        break
                self.resume = None
        self.status.setText(
            f"{len(lines)} / {len(self.report['cards'])} contrôles · session active"
        )

    def open_check(self):
        from ..blackbox.settings import AXES
        from .checks import open_checks

        card = self.rows[self.grid.currentRow()]
        target = open_checks(
            self,
            self.explorer.cache,
            self.panel.sessions or [self.session],
            (self.session["sha256"], self.session["offset"]),
            AXES.index(card["scope"]["axis"]),
            card["rule_id"],
        )

        if target:
            self.reject()
            self.panel.open_proof.emit(target)

    def select(self, row, *_):
        self.check.setEnabled(
            row >= 0 and self.rows[row]["status"] in ("review", "no_deviation")
        )
        self.sources.clear()
        self.source_changed()
        self.detail.clear()
        self.toggle.setEnabled(row >= 0)
        if row < 0:
            return
        c = self.rows[row]
        rule = self.rules[c["rule_id"]]
        self.toggle.setText("Réafficher" if self.masked(c) else "Masquer")
        self.detail.setText(
            f"{rule['check']} {rule['alternative']}\n{c['rule_id']} · v{c['rule_version']} · {reason(c['reason'])}"
        )
        if rpm := c.get("rpm_context"):
            self.detail.setText(
                self.detail.text()
                + f" · Régime mécanique calculé avec {rpm['poles']} pôles ({rpm['source']})"
            )
        for key in c["passage_ids"]:
            p = self.report["passages"][key]
            state = "présent" if p["hit"] else "absent"
            self.sources.addItem(
                f"Source · {self.time(p)} · critère {state} · {measures(p['measures'])}",
                p["reference"],
            )
        if not c["passage_ids"]:
            for key in c["evidence_ids"]:
                proof = self.report["evidence"][key]
                self.sources.addItem(
                    "Source · " + measures([proof]), proof["reference"]
                )
            if not c["evidence_ids"]:
                self.sources.addItem("Aucune mesure disponible")

    def time(self, p):
        return f"{(p['at_us'] - self.session['first_us']) / 1e6:.3f} s"

    def source_changed(self):
        self.witnesses.clear()
        self.witness_changed()
        self.open_source.setEnabled(bool(self.sources.currentData()))
        i = self.sources.currentIndex()
        if i < 0:
            return
        c = self.rows[self.grid.currentRow()]
        if not c["passage_ids"]:
            self.witnesses.addItem(ABSENT[c["witness_status"]])
            return
        p = self.report["passages"][c["passage_ids"][i]]
        self.origin = p
        if not p["witnesses"]:
            self.witnesses.addItem(ABSENT[p["witness_status"]])
        for w in p["witnesses"]:
            b = self.report["passages"][w["passage_id"]]
            title = "Contre-exemple" if w["counterexample"] else "Témoin"
            self.witnesses.addItem(
                f"{title} · rang {w['rank']} · {self.time(b)} · distance {w['distance']:.5f} · {measures(b['measures'])}",
                b["reference"],
            )

    def witness_changed(self):
        for button in (self.open_witness, self.compare, self.exclude):
            button.setEnabled(bool(self.witnesses.currentData()))

    def open_reference(self, combo):
        self.target = combo.currentData()
        self.accept()

    def pair(self):
        axis = self.rows[self.grid.currentRow()]["scope"]["axis"]
        w = self.origin["witnesses"][self.witnesses.currentIndex()]
        b = self.report["passages"][w["passage_id"]]
        return self.stops[axis, self.origin["anchor"]], self.stops[axis, b["anchor"]]

    def compare_pair(self):
        dialog = PairDialog(
            self, self.explorer.cache, [(self.session, s) for s in self.pair()]
        )
        dialog.exec()
        dialog.deleteLater()

    def exclude_selected(self):
        try:
            exclude_pair(self.explorer.cache, *self.pair(), True)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self.resume = self.rows[self.grid.currentRow()]["passage_ids"][
            self.sources.currentIndex()
        ]
        self.panel.pairs_changed.emit()
        self.start()

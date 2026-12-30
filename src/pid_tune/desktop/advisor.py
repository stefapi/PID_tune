"""Inspect a fresh session snapshot. Visibility is independent of evidence."""

import sqlite3
from functools import partial

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..advisor import inspect_session
from ..advisor.plan import identity
from ..analysis.chain import chain
from ..blackbox.settings import AXES
from ..storage.annotations import exclude_pair
from .advanced import AdvancedPanel
from .events import NAMES, EventWorker
from .filter_advisor import FilterPanel
from .gains import GainsPanel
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
    "recommended": "Recommandée",
    "confirm": "À confirmer",
    "blocked": "Bloquée",
    "optional": "Optionnelle",
    "clear": "Sans écart observé",
    "pending": "Calcul en cours",
    "insufficient": "Données insuffisantes",
}
FAMILIES = {
    "notches": "Mécanique et RPM",
    "motors": "Moteurs",
    "filters": "Filtres",
    "pid": "PID",
    "feedforward": "Avance et radio",
    "transients": "Transitoires",
    "yaw": "Ressenti",
}
REGIMES = {
    "rpm": "Régime moteur",
    "mixed": "Mixte",
    "low": "Gaz bas",
    "rise": "Reprise",
}
PRIORITIES = {
    "recommended": "En premier",
    "confirm": "Ensuite",
    "blocked": "En attente",
    "insufficient": "En attente",
    "optional": "Préférences",
    "clear": "Sans écart",
    "pending": "En attente",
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
    "pilot_objective_required": "Choisir un objectif de lacet",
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


def parameter_text(p):
    units = {
        "raw": "brut",
        "count": "nombre",
        "bool": "booléen",
        "poles": "pôles",
        "enum": "mode",
    }
    if p["value"] is None:
        return reason(f"{p['state']}:{p['key']}")
    return f"{p['key']} = {p['value']} ({units.get(p['unit'], p['unit'])})"


class AdvisorDialog(QDialog):
    def __init__(self, panel, prepared=None, focus=None, selected=False):
        super().__init__(panel)
        self.panel = panel
        self.explorer = panel.explorer
        self.session = self.explorer.session
        self.settings = panel.settings
        self.target = None
        self.resume = None
        self.worker = None
        self.setWindowTitle(
            f"Tuning Advisor · {self.session.get('file', '')} · Session {self.session.get('index', 1)} · Acro libre"
        )
        self.resize(1130, 790)
        self.stage = next(
            (
                s
                for s in chain(self.session).stages
                if s.key == "gyro_lpf2" and s.modeled
            ),
            None,
        )
        layout = QVBoxLayout(self)
        self.summary = label()
        self.summary.setObjectName("eyebrow")
        layout.addWidget(self.summary)
        shared = QHBoxLayout()
        layout.addLayout(shared)
        self.pages = QTabWidget()
        layout.addWidget(self.pages, 1)
        self.gains = GainsPanel(self)
        self.pages.addTab(self.gains, "PID et feedforward")
        controls = QWidget()
        self.pages.addTab(controls, "Contrôles")
        self.filter_panel = FilterPanel(self)
        self.pages.addTab(self.filter_panel, "Filtres et RPM")
        self.advanced = AdvancedPanel(self)
        self.pages.addTab(self.advanced, "Gaz, I et radio")
        self.overview = QWidget()
        self.pages.addTab(self.overview, "Synthèse")
        overview = QVBoxLayout(self.overview)
        self.verdict = label()
        self.verdict.setWordWrap(True)
        overview.addWidget(self.verdict)
        self.priorities = table(["Contrôle", "Décision", "Prérequis"])
        overview.addWidget(self.priorities, 1)
        self.priorities.cellDoubleClicked.connect(
            lambda i, _: self.follow(self.plan["order"][i])
        )
        self.inspect_button = QPushButton("Examiner le contrôle sélectionné")
        self.inspect_button.clicked.connect(
            lambda: self.follow(self.plan["order"][self.priorities.currentRow()])
        )
        overview.addWidget(self.inspect_button)
        self.pages.setCurrentWidget(self.overview)
        if focus:
            self.pages.setCurrentIndex(1)
        layout = QVBoxLayout(controls)
        filters = QHBoxLayout()
        layout.addLayout(filters)
        self.filters = []
        for title, items in (
            ("Toutes familles", FAMILIES),
            ("Tous axes", {a: NAMES[a] for a in AXES}),
            ("Tous régimes", REGIMES),
            ("Toutes priorités", {p: p for p in PRIORITIES.values()}),
            ("Tous états", STATES),
        ):
            box = QComboBox()
            box.setAccessibleName(title)
            box.addItem(title, None)
            for value, name in items.items():
                box.addItem(name, value)
            (shared if title == "Tous axes" else filters).addWidget(box)
            self.filters.append(box)
        self.objective = QComboBox()
        self.objective.addItem("Lacet · sans objectif", None)
        for key, name in (
            ("preserve", "Conserver"),
            ("progressive", "Plus progressif"),
            ("responsive", "Plus réactif"),
        ):
            self.objective.addItem(name, key)
        filters.addWidget(self.objective)
        scope = QHBoxLayout()
        layout.addLayout(scope)
        self.selection = QComboBox()
        self.selection.addItem("Session entière · Acro libre", None)
        if self.explorer.plot.traces and self.explorer.strip.selection:
            a, b = self.explorer.strip.selection
            self.selection.addItem(f"Courbes · trames [{a}, {b}[ · Acro libre", (a, b))
            if selected and (a, b) != (0, self.session["frames"]):
                self.selection.setCurrentIndex(1)
        if selected:
            self.filters[1].setCurrentIndex(1 + self.explorer.axis.currentIndex())
        shared.addWidget(self.selection, 1)
        self.blockers = QPushButton("Prérequis et liens")
        self.dependencies = QMenu(self.blockers)
        self.blockers.setMenu(self.dependencies)
        scope.addWidget(self.blockers)
        self.trial = QPushButton("Essai statique · LPF 2 gyro…")
        self.trial.clicked.connect(self.open_trial)
        scope.addWidget(self.trial)
        self.first = QPushButton("Premier contrôle")
        self.first.clicked.connect(self.open_first)
        scope.addWidget(self.first)
        for box in self.filters:
            box.currentIndexChanged.connect(self.refresh)
        self.filters[1].currentIndexChanged.connect(self.show_tables)
        self.objective.currentIndexChanged.connect(self.start)
        self.selection.currentIndexChanged.connect(self.start)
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
            [
                "Priorité",
                "Contrôle",
                "Axe",
                "Régime",
                "État",
                "Cas / évaluables",
                "Contre-exemples¹",
            ]
        )
        self.grid.currentCellChanged.connect(self.select)
        layout.addWidget(self.grid, 1)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(155)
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
            "¹ Liens vers un geste comparable sans le phénomène observé. Un geste peut servir plusieurs fois. Contrôles exploratoires en Acro libre. Voir les propositions dans PID et feedforward."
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
        self.plan = self.report["plan"]
        self.by_id = {identity(c): c for c in self.report["cards"]}
        self.refresh()
        self.show_tables()
        result = self.plan["synthesis"]
        lines = [
            f"{key} · {p['current']} → {p['lower']} à {p['upper']} {p['unit']} · Δ {p['delta_lower']:+} à {p['delta_upper']:+} · premier essai {p['first_trial']}"
            for key, p in result["proposals"].items()
        ]
        if not lines:
            lines.append(
                "Aucune plage qualifiée pour ce vol. Les simulations de filtres et de TPA restent théoriques."
            )
        hints = [
            row["hypothesis"]
            for row in (*self.plan["gains"]["rows"], *self.plan["filters"]["stages"])
            if "hypothesis" in row
        ]
        if hints:
            lines.append(
                "Confiance faible · Hypothèses indépendantes à examiner après les contrôles prioritaires"
            )
            lines.extend(
                f"{h['parameter']} · {h['current']} → {h['value']} {h['unit'] if h['unit'] == 'Hz' else ''} ({h['delta']:+d})"
                for h in hints
            )
        if result["conflicts"]:
            lines.append("Conflits · " + ", ".join(result["conflicts"]))
        lines.append(
            "Tous les axes et contrôles, y compris les contrôles masqués. Une inspection recommandée ne prescrit aucun changement."
        )
        self.verdict.setText("\n".join(lines))
        fill(
            self.priorities,
            [
                [
                    self.describe(k),
                    STATES[item["status"]],
                    ", ".join(self.describe(b) for b in item["blocked_by"]) or "—",
                ]
                for k in self.plan["order"]
                for item in [self.plan["checks"][k]]
            ],
        )
        self.inspect_button.setEnabled(bool(self.plan["order"]))
        self.priorities.selectRow(0)

    def show_tables(self):
        if self.report:
            self.gains.present(self.report, self.filters[1].currentData())
            self.filter_panel.present(self.report, self.filters[1].currentData())
            self.advanced.present(self.report, self.filters[1].currentData())

    def start(self):
        if self.worker:
            return
        self.selection.setEnabled(False)
        self.objective.setEnabled(False)
        self.report = None
        self.priorities.setRowCount(0)
        self.inspect_button.setEnabled(False)
        self.verdict.setText("Calcul des preuves de la session…")
        self.gains.clear()
        self.advanced.clear("Calcul des preuves de la session…")
        self.filter_panel.clear("Calcul des preuves de la session…")
        self.gains.title.setText("Calcul des preuves de la session…")
        self.refresh()
        self.status.setText("Calcul des preuves de la session…")
        self.worker = EventWorker(
            self.explorer,
            partial(
                inspect_session,
                objective=self.objective.currentData(),
                frames=self.selection.currentData(),
            ),
        )
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def complete(self):
        job = self.worker
        self.worker = None
        job.deleteLater()
        self.selection.setEnabled(True)
        self.objective.setEnabled(True)
        if self.session is not self.explorer.session:
            self.reject()
        elif job.result:
            self.present(job.result)
        else:
            self.advanced.clear(job.error or "Analyse indisponible")
            self.filter_panel.clear(job.error or "Analyse indisponible")
            self.verdict.setText(job.error or "Analyse indisponible")
            self.gains.title.setText(job.error or "Analyse indisponible")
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
        self.first.setEnabled(False)
        self.summary.clear()
        if not self.report:
            return
        lines = []
        selected = [box.currentData() for box in self.filters]
        for key in self.plan["order"]:
            c = self.by_id[key]
            decision = self.plan["checks"][key]
            status = decision["status"]
            regime = c["scope"]["regime"]
            fields = (
                c["rule_id"].split(".")[0],
                c["scope"]["axis"],
                regime,
                PRIORITIES[status],
                status,
            )
            if any(
                wanted and wanted != actual
                for wanted, actual in zip(selected, fields, strict=True)
            ):
                continue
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
                    PRIORITIES[status],
                    RULE_NAMES[c["rule_id"]],
                    NAMES[c["scope"]["axis"]],
                    REGIMES[regime],
                    ("Masqué · " if masked else "") + STATES[status],
                    f"{c['count']} / {c['eligible']}",
                    str(sum(links)) if links else "Sans témoin" if ids else "—",
                ]
            )
        self.primary = next(
            (
                k
                for k in self.plan["order"]
                if self.plan["checks"][k]["action"] and not self.masked(self.by_id[k])
            ),
            None,
        )
        self.first.setEnabled(bool(self.primary))
        states = [v["status"] for v in self.plan["checks"].values()]
        title = (
            "À vérifier · " + self.describe(self.primary)
            if self.primary
            else (
                "Aucun changement justifié sur les conditions analysées"
                if self.plan["all_clear"]
                else "Aucun contrôle visible exploitable"
            )
        )
        self.summary.setText(
            f"{title}  ·  {states.count('clear')} sans écart  ·  {states.count('blocked')} bloqués  ·  {states.count('insufficient')} insuffisants"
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
            f"{len(lines)} / {len(self.report['cards'])} cartes · {len(self.plan['controls'])} contrôles distincts avant filtrage"
        )

    def describe(self, key):
        name, axis = key.split("/")
        return f"{RULE_NAMES.get(name, 'Pic mécanique')} · {NAMES[axis]}"

    def open_first(self):
        self.follow(self.primary)

    def follow(self, key):
        self.pages.setCurrentIndex(1)
        for box in self.filters:
            box.setCurrentIndex(0)
        card = self.by_id[key]
        if self.masked(card):
            self.hidden.setChecked(True)
        self.grid.selectRow(self.rows.index(card))

    def open_trial(self):
        from .trial import TrialDialog

        card = self.rows[self.grid.currentRow()]
        dialog = TrialDialog(self, self.session, self.stage, self.explorer)
        dialog.reference = self.sources.currentData() or ""
        dialog.axis.setCurrentIndex(AXES.index(card["scope"]["axis"]))
        dialog.refresh()
        dialog.exec()
        dialog.deleteLater()

    def open_check(self):
        card = self.rows[self.grid.currentRow()]
        self.verify_rule(card["scope"]["axis"], card["rule_id"])

    def verify_rule(self, axis, rule):
        from .checks import open_checks

        target = open_checks(
            self,
            self.explorer.cache,
            self.panel.sessions or [self.session],
            (self.session["sha256"], self.session["offset"]),
            AXES.index(axis),
            rule,
        )

        if target:
            self.reject()
            self.panel.open_proof.emit(target)

    def select(self, row, *_):
        self.check.setEnabled(
            row >= 0
            and self.selection.currentData() is None
            and self.rows[row]["status"] in ("review", "no_deviation")
        )
        self.check.setToolTip(
            "Les fiches avant/après exigent la session entière en Acro libre."
        )
        self.trial.setEnabled(False)
        self.blockers.setEnabled(False)
        self.dependencies.clear()
        self.sources.clear()
        self.source_changed()
        self.detail.clear()
        self.toggle.setEnabled(row >= 0)
        if row < 0:
            return
        c = self.rows[row]
        rule = self.rules[c["rule_id"]]
        self.toggle.setText("Réafficher" if self.masked(c) else "Masquer")
        key = identity(c)
        axis = c["scope"]["axis"]
        decision = self.plan["checks"][key]
        self.trial.setEnabled(bool(self.stage and c["rule_id"].startswith("filters.")))
        self.trial.setToolTip(
            "Variante locale sur la preuve choisie"
            if self.stage
            else "LPF 2 gyro non modélisable"
        )
        lines = [
            f"{rule['check']} {rule['alternative']}",
            f"{c['rule_id']} · v{c['rule_version']} · {reason(c['reason'])}",
        ]
        blockers = decision["blocked_by"]
        if blockers:
            lines.insert(
                0,
                "Bloquée · vérifier d’abord "
                + ", ".join(self.describe(k) for k in blockers),
            )
            for parent in blockers:
                if parent in self.by_id:
                    self.dependencies.addAction(
                        self.describe(parent), partial(self.follow, parent)
                    )
        related = decision.get("related", [])
        if related:
            self.dependencies.addSection("Même réglage")
            for link in related:
                self.dependencies.addAction(
                    self.describe(link), partial(self.follow, link)
                )
        params = " · ".join(parameter_text(p) for p in c["parameters"])
        lines.append(params)
        if decision["status"] == "recommended":
            lines.insert(0, "Vérification recommandée · aucune modification qualifiée")
        if len(decision["axes"]) > 1:
            lines.append(
                "Réglage commun · roulis, tangage et lacet · un seul contrôle du paramètre"
            )
        lines.extend(
            [
                f"Prérequis · {rule['required']}",
                f"Intérêt · {rule['benefit']} Contrepartie · {rule['tradeoff']}",
                "Confiance dans la mesure "
                + (
                    "limitée"
                    if c["observation_confidence"] == "limited"
                    else "insuffisante"
                )
                + " · "
                + (
                    "Contrôle exploratoire"
                    if decision["action"]
                    else "Aucune action proposée"
                )
                + " · Betaflight "
                + self.report["firmware_scope"],
            ]
        )
        if rpm := c.get("rpm_context"):
            lines.append(
                f"Régime mécanique calculé avec {rpm['poles']} pôles ({rpm['source']})"
            )
        context = self.report["context"].get(axis, {})
        if c["rule_id"] == "pid.stop":
            if power := context.get("d_power"):
                lines.append(
                    f"Puissance D 100–400 Hz · {power['value']:.3g} unités² · {power['windows']} fenêtres · seuil non qualifié"
                )
                self.dependencies.addAction(
                    "D · première fenêtre", partial(self.jump, power["reference"])
                )
            for peak in context.get("peaks", []):
                self.dependencies.addAction(
                    peak["detail"], partial(self.jump, peak["reference"])
                )
        self.blockers.setEnabled(not self.dependencies.isEmpty())
        self.detail.setPlainText("\n".join(lines))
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
        self.jump(combo.currentData())

    def jump(self, ref):
        self.target = ref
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

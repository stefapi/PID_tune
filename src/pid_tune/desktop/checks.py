"""Local before/after inspections from Compare and Advisor."""

import json
import sqlite3

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..advisor import verification as v
from ..blackbox.settings import AXES
from ..storage import checks
from ..storage.profiles import live_flights
from .advisor import METRICS, RULE_NAMES, reason
from .configuration import ConfigurationDialog, signed, title
from .events import NAMES
from .gains import METRIC_NAMES
from .maneuvers import table
from .response import label
from .stop_response import fill

METRIC = (
    METRIC_NAMES
    | METRICS
    | {
        "tracking": "Suivi RMS · classes communes",
        "gyro": "Gyro RMS · bande commune",
    }
)
ERRORS = (ValueError, KeyError, OSError, sqlite3.Error)


def combo(row, caption):
    if caption:
        row.addWidget(QLabel(caption))
    box = QComboBox()
    box.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    box.currentTextChanged.connect(box.setToolTip)
    row.addWidget(box, 1)
    return box


def button(row, text, slot):
    b = QPushButton(text)
    b.clicked.connect(slot)
    row.addWidget(b)
    return b


class Job(QThread):
    def __init__(self, func, args, previous):
        super().__init__()
        self.func, self.args, self.previous = func, args, previous
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = self.func(*self.args, cancelled=self.isInterruptionRequested)
        except InterruptedError:
            self.error = "Calcul annulé"
        except ERRORS as exc:
            self.error = str(exc)


def describe(data):
    c = data["criteria"]
    lines = [
        c["check"],
        c["required"],
        c["tradeoff"],
        "Note pilote · " + (c["note"] or "—"),
        "Objectif lacet · "
        + {
            "preserve": "Conserver",
            "progressive": "Progressif",
            "responsive": "Réactif",
        }.get(c["objective"], "Non précisé")
        if c["rule"] == "yaw.feel"
        else "Acro libre · sessions entières",
        f"Réglage examiné · {c['parameter']} · {NAMES[c['axis']]} · {c['rule']} · v{data['a']['card']['rule_version']}",
    ]
    if p := data["a"].get("proposal"):
        lines.append(
            f"A · {p['current']} → {p['lower']} à {p['upper']} {p['unit']} · Δ {p['delta_lower']:+} à {p['delta_upper']:+} · premier essai {p['first_trial']} · calibration {p['calibration']} · baisse minimale {p['minimum_effect']:g}"
        )
        lines.append(
            "Tolérances de A · "
            + ", ".join(
                f"{METRIC.get(k, k)} {limit:g}" for k, limit in p["tolerances"].items()
            )
        )
        if trial := data.get("summary", {}).get("trial"):
            status = {
                "unverified": "non vérifié",
                "inside": "dans la plage",
                "outside": "hors plage",
                "unchanged": "inchangé",
            }[trial["state"]]
            lines.append(
                "B · "
                + status
                + (f" · Δ {trial['delta']:+}" if trial["delta"] is not None else "")
            )
    for k in ("a", "b"):
        if k not in data:
            continue
        side = data[k]
        f = v.frozen_flight(side)
        card = side["card"]
        machine = (
            f"{f.snapshot.name} · {f.uid[:8]}"
            if f.uid and f.snapshot
            else "non confirmé"
        )
        lines.extend(
            [
                f"{k.upper()} · {title(f)} · {machine} · {f.log['firmware'] or 'Firmware inconnu'}",
                f"{reason(card['reason'])} · {card['count']} / {card['eligible']} cas · exclusions de session {side['excluded'] if side['excluded'] is not None else '—'} · pôles {f.poles[0] or '—'} ({f.poles[1]})",
            ]
        )
        for ref in dict.fromkeys(p["reference"] for p in side["proofs"]):
            obj = json.loads(ref)
            lines.append(
                f"Preuve · trames {obj['anchors'][0][0]}–{obj['anchors'][1][0]} · {', '.join(obj['signals'])}"
            )
    if "summary" in data:
        summary = data["summary"]
        lines.append(
            "Changements observés · "
            + (", ".join(summary["changed"]) or "aucun vérifiable")
        )
        if m := data.get("match"):
            lines.append(
                f"Témoin F07 · trames {m['anchors'][0]} et {m['anchors'][1]} · rang {m['rank']} · distance {m['distance']:.5f} · {data['refused']} refus"
            )
        elif c["rule"] in v.STOP_RULES:
            lines.append("Arrêts représentatifs indépendants · aucun témoin commun")
        if common := data.get("common"):
            lo, hi = common["band"]
            bins = ", ".join(f"{10 * k}–{10 * k + 10}" for k in common["gas"])
            lines.append(f"Gaz communs (%) · {bins} · gyro {lo:g}–{hi:g} Hz")
            lines.append(
                "Fenêtres retenues / écartées · "
                + " · ".join(
                    f"{name} {x} / {y}"
                    for name, (x, y) in zip("AB", common["windows"], strict=True)
                )
            )
        else:
            lines.append(data["refusal"])
        lines.extend(summary["blocks"])
    return "\n".join(lines)


class ChecksDialog(QDialog):
    def __init__(self, parent, cache, flights, active=0, axis=0, rule="pid.stop"):
        super().__init__(parent)
        self.setWindowTitle("Vérifications avant / après · Tuning Advisor")
        self.resize(1060, 760)
        self.cache = cache
        self.flights = {f.key: f for f in flights}
        self.job = None
        self.record = None
        self.target = None
        layout = QVBoxLayout(self)
        self.body = QWidget()
        layout.addWidget(self.body, 1)
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)

        def row():
            r = QHBoxLayout()
            body.addLayout(r)
            return r

        line = row()
        self.history = combo(line, "Fiche")
        self.revisions = combo(line, "Révision")
        self.archive = button(line, "Archiver", self.toggle)
        self.new = button(
            line, "Nouvelle fiche", lambda: self.history.setCurrentIndex(0)
        )
        self.form = QWidget()
        body.addWidget(self.form)
        form = QVBoxLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        form.addWidget(
            QLabel(
                "Nouvelle référence · Acro libre sur toute la session, indépendamment des plages de la comparaison."
            )
        )
        top = QHBoxLayout()
        form.addLayout(top)
        self.source = combo(top, "Vol A")
        for f in flights:
            self.source.addItem(title(f), f.key)
        self.source.setCurrentIndex(active)
        self.rule = combo(top, "Contrôle")
        for rid, name in RULE_NAMES.items():
            self.rule.addItem(name, rid)
        for rid in v.GAIN_RULES:
            self.rule.addItem("Plage qualifiée · " + rid[5:], rid)
        self.rule.setCurrentIndex(self.rule.findData(rule))
        self.axis = combo(top, "Axe")
        for name in AXES:
            self.axis.addItem(NAMES[name], name)
        self.axis.setCurrentIndex(axis)
        opts = QHBoxLayout()
        form.addLayout(opts)
        self.parameter = combo(opts, "Réglage")
        self.direction = combo(opts, "Cible attendue")
        self.objective = combo(opts, "Objectif lacet")
        for text, code in (
            ("Non précisé", None),
            ("Conserver", "preserve"),
            ("Progressif", "progressive"),
            ("Réactif", "responsive"),
        ):
            self.objective.addItem(text, code)
        self.note = QLineEdit()
        self.note.setPlaceholderText(
            "Note pilote · modification prévue, distincte des valeurs lues"
        )
        self.note.setMaxLength(1000)
        form.addWidget(self.note)
        self.freeze = button(form, "Figer la référence A", self.prepare)
        self.freeze.setEnabled(bool(flights))
        self.rule.currentIndexChanged.connect(self.criteria)
        self.axis.currentIndexChanged.connect(self.criteria)
        self.actions = QWidget()
        body.addWidget(self.actions)
        actions = QHBoxLayout(self.actions)
        actions.setContentsMargins(0, 0, 0, 0)
        self.refresh_a = button(actions, "Réévaluer A", self.reevaluate)
        self.other = combo(actions, "Prochain vol B")
        self.evaluate = button(actions, "Évaluer B", self.compare)
        self.config = button(actions, "Réglages figés…", self.settings)
        links = row()
        self.proofs = combo(links, "Preuve")
        self.jump = button(links, "Ouvrir dans Courbes", self.open_proof)
        self.outcome = label()
        body.addWidget(self.outcome)
        self.grid = table(
            [
                "Rôle",
                "Indicateur",
                "Sens attendu",
                "A",
                "B",
                "B − A",
                "Unité",
                "Lecture",
            ]
        )
        self.grid.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Interactive
        )
        self.grid.setColumnWidth(1, 235)
        body.addWidget(self.grid, 2)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        body.addWidget(self.details, 3)
        self.status = label()
        layout.addWidget(self.status)
        self.history.currentIndexChanged.connect(self.select)
        self.revisions.currentIndexChanged.connect(self.display)
        self.criteria()
        self.reload()

    def criteria(self):
        r = v.RULE[self.rule.currentData()]
        yaw = r.rule_id == "yaw.feel"
        if yaw:
            self.axis.setCurrentIndex(2)
        self.axis.setEnabled(not yaw)
        self.objective.setEnabled(yaw)
        self.parameter.clear()
        for key in r.parameters:
            self.parameter.addItem(key.format(axis=self.axis.currentData()))
        self.direction.setEnabled(r.rule_id not in v.GAIN_RULES)
        self.direction.clear()
        for sign, text in ((-1, "Baisse"), (1, "Hausse")):
            self.direction.addItem(text + " · " + METRIC[r.target_metric], sign)
        self.direction.setCurrentIndex(int(r.target_metric in v.HIGHER))
        if self.record is None:
            self.details.setPlainText(
                "\n".join(
                    [
                        r.check,
                        r.required,
                        r.tradeoff,
                        "À surveiller · "
                        + METRIC[r.guard_metric]
                        + " et mesures de suivi et de bruit sur classes communes.",
                    ]
                )
            )

    def reload(self, uid=None):
        self.items = checks.records(self.cache)
        self.history.blockSignals(True)
        self.history.clear()
        self.history.addItem("Nouvelle référence…")
        seen = set()
        for item in self.items:
            if item.uid in seen:
                continue
            seen.add(item.uid)
            c = item.data["criteria"]
            name = item.data["a"]["log"]["file"]
            self.history.addItem(
                ("Archivée · " if item.archived else "")
                + f"{name} · {c['parameter']} · {item.uid[:8]}",
                item.uid,
            )
        self.history.setCurrentIndex(max(0, self.history.findData(uid)) if uid else 0)
        self.history.blockSignals(False)
        self.select()

    def select(self):
        self.revisions.blockSignals(True)
        self.revisions.clear()
        self.versions = [r for r in self.items if r.uid == self.history.currentData()]
        for r in self.versions:
            self.revisions.addItem(
                f"r{r.revision} · {r.created} UTC · "
                + ("archivée" if r.archived else "A/B" if "b" in r.data else "A")
            )
        self.revisions.blockSignals(False)
        self.display()

    def display(self):
        index = self.revisions.currentIndex()
        self.record = item = self.versions[index] if index >= 0 else None
        self.form.setVisible(not item)
        self.actions.setVisible(bool(item))
        self.archive.setEnabled(index == 0)
        self.archive.setText("Rouvrir" if item and item.archived else "Archiver")
        self.grid.setRowCount(0)
        self.other.clear()
        self.proofs.clear()
        self.jump.setVisible(bool(item))
        self.proofs.setEnabled(bool(item))
        self.jump.setEnabled(False)
        self.new.setEnabled(bool(item))
        if not item:
            self.note.clear()
            self.outcome.setText(
                "La sélection de B devient disponible après enregistrement de A."
            )
            self.status.setText(
                "Ouvrir des vols pour créer une fiche." if not self.flights else ""
            )
            self.criteria()
            return
        d = item.data
        c = d["criteria"]
        self.details.setPlainText(describe(d))
        self.config.setEnabled("b" in d)
        active = index == 0 and not item.archived
        a = self.flights.get(tuple(d["a"]["key"]))
        self.refresh_a.setEnabled(active and bool(a) and c["rule"] in v.RULE)
        stale = []
        missing = []
        for k in ("a", "b"):
            if k not in d:
                continue
            f = self.flights.get(tuple(d[k]["key"]))
            if not f:
                missing.append(k.upper())
            else:
                for proof in d[k]["proofs"]:
                    key = proof["key"]
                    self.proofs.addItem(
                        f"{k.upper()} · {title(f)} · {METRIC.get(key, key)}",
                        (f.key, proof["reference"]),
                    )
                try:
                    if v.signature(self.cache, f) != d[k]["signature"]:
                        stale.append(k.upper())
                except ERRORS:
                    stale.append(k.upper())
        self.jump.setEnabled(bool(self.proofs.count()))
        rule = v.RULE.get(c["rule"])
        if not rule or d["version"] != v.version(rule):
            stale.append("règle")
        self.status.setText(
            " · ".join(
                [
                    *(["Obsolète · " + ", ".join(stale)] if stale else []),
                    *(
                        ["Sources non ouvertes · " + ", ".join(missing)]
                        if missing
                        else []
                    ),
                    "Historique en lecture seule"
                    if not active
                    else "Une réévaluation ajoute une révision.",
                ]
            )
        )
        if active and a and "A" not in stale and "règle" not in stale:
            for f in self.flights.values():
                if f.key != a.key:
                    self.other.addItem(title(f), f.key)
                    if list(f.key) == d.get("b", {}).get("key"):
                        self.other.setCurrentIndex(self.other.count() - 1)
        self.evaluate.setEnabled(bool(self.other.count()))
        summary = d.get("summary")
        if summary:
            rows = summary["rows"]
            values = summary["observed"]
            observed = f"{c['parameter']} · " + (
                f"{values[0]} → {values[1]}" if values else "non comparable"
            )
            self.outcome.setText(
                (
                    "Compromis descriptif · cible dans le sens attendu et contrepartie en sens inverse. "
                    if summary["tradeoff"]
                    else ""
                )
                + observed
                + " · Attribution indéterminée. "
                + " · ".join(summary["blocks"])
            )
        else:
            self.outcome.setText(
                "A figée · sélectionner un autre vol ouvert pour évaluer la modification."
            )
            rows = [
                v.indicator(
                    p["key"],
                    p["unit"],
                    p["value"],
                    None,
                    v.expected(c, p["key"]),
                )
                for p in d["a"]["proofs"]
            ]

        def number(x):
            return "—" if x is None else f"{x:.6g}"

        fill(
            self.grid,
            [
                [
                    "Cible"
                    if r["key"] == c["target"]
                    else "Surveillance"
                    if r["direction"] or r["key"] == c["guard"]
                    else "Contexte",
                    METRIC.get(r["key"], r["key"]),
                    {-1: "Baisse", 0: "—", 1: "Hausse"}[r["direction"]],
                    number(r["a"]),
                    number(r["b"]),
                    signed(r["delta"]),
                    r["unit"],
                    r["state"],
                ]
                for r in rows
            ],
        )

    def open_proof(self):
        self.target = self.proofs.currentData()
        self.accept()

    def settings(self):
        flights = [v.frozen_flight(self.record.data[k]) for k in ("a", "b")]
        dialog = ConfigurationDialog(self, flights, flights[0])
        dialog.exec()
        dialog.deleteLater()

    def toggle(self):
        try:
            item = self.record
            self.reload(
                checks.save(self.cache, item.data, item, archived=not item.archived)
            )
        except ERRORS as exc:
            self.status.setText(str(exc))

    def prepare(self):
        args = (
            self.flights[self.source.currentData()],
            self.rule.currentData(),
            self.axis.currentData(),
            self.parameter.currentText(),
            self.direction.currentData(),
            self.note.text(),
            self.objective.currentData() if self.objective.isEnabled() else None,
        )
        self.start(v.freeze, args)

    def reevaluate(self):
        d = self.record.data
        c = d["criteria"]
        self.start(
            v.freeze,
            (
                self.flights[tuple(d["a"]["key"])],
                c["rule"],
                c["axis"],
                c["parameter"],
                c["direction"],
                c["note"],
                c["objective"],
            ),
        )

    def compare(self):
        d = self.record.data
        self.start(
            v.evaluate,
            (
                d,
                self.flights[tuple(d["a"]["key"])],
                self.flights[self.other.currentData()],
            ),
        )

    def start(self, func, args):
        self.body.setEnabled(False)
        self.status.setText("Analyse des preuves en cours…")
        self.job = Job(func, (self.cache, *args), self.record)
        self.job.finished.connect(self.complete)
        self.job.start()

    def complete(self):
        job = self.job
        if not job:
            return
        self.job = None
        self.body.setEnabled(True)
        job.deleteLater()
        if not job.result:
            prefix, sep, code = job.error.partition(" · ")
            self.status.setText(
                prefix + sep + reason(code) if sep else job.error or "Calcul interrompu"
            )
            return
        try:
            uid = checks.save(self.cache, job.result, job.previous)
            self.reload(uid)
        except ERRORS as exc:
            self.status.setText(str(exc))

    def done(self, result):
        if self.job:
            self.job.requestInterruption()
            self.job.wait()
            self.job.deleteLater()
            self.job = None
        super().done(result)


def open_checks(parent, cache, sessions, active=None, axis=0, rule="pid.stop"):
    from PySide6.QtWidgets import QMessageBox

    try:
        flights = live_flights(cache, [s for s in sessions if s.get("frames")])
        index = next((i for i, f in enumerate(flights) if f.key == active), 0)
        d = ChecksDialog(parent, cache, flights, index, axis, rule)
        d.exec()
        d.deleteLater()
        return d.target
    except ERRORS as exc:
        QMessageBox.warning(parent, "Fiches indisponibles", str(exc))

"""Browse eligible control inputs and inspect explicit refusals."""

import sqlite3
from collections import Counter
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..analysis.paired_stops import HARD_REFUSALS
from ..analysis.witness_inputs import GRID_US
from ..analysis.witness_ranking import rank
from ..analysis.witnesses import LIMITS, load, source
from ..storage.annotations import exclude_pair, pair_exclusions
from ..storage.profiles import live_flights
from .configuration import ConfigurationDialog
from .maneuvers import table
from .paired_stops import PairDialog
from .response import label
from .series import COLORS, Curves, Series
from .stop_response import fill

AXIS_NAMES = {"roll": "Roulis", "pitch": "Tangage", "yaw": "Lacet"}
CRITERIA = {
    **AXIS_NAMES,
    "shape": "Forme",
    "peak": "Pic",
    "slope": "Pente sur 10 ms",
    "gas": "Gaz",
    "motor_hz": "Régime moteur",
    "cell_v": "Tension par cellule",
}
REASONS = {
    "pair_excluded": "Paire écartée",
    **{
        "missing_" + axis: "Consigne indisponible · " + name
        for axis, name in AXIS_NAMES.items()
    },
    "missing_inputs": "Consignes incomplètes",
    "overlap": "Fenêtres recouvrantes",
    "machine": "Machine à confirmer",
    "excluded": "Geste exclu ou mal classé",
    "method": "Profil incompatible",
    "axis": "Autre axe",
    "direction": "Sens opposé",
    "short": "Historique inférieur à 150 ms",
    "unknown_gas": "Gaz inconnus",
    "regime": "Autre régime de gaz",
    "peak": "Écart de pic",
    "duration": "Écart de durée",
    "gas": "Écart de gaz",
    "clock": "Horloge invalide",
    "no_acro": "Aucune plage Acro libre",
    "no_commands": "Consignes indisponibles",
    "outside": "Aucun arrêt sur cet axe dans la plage",
    "no_stops": "Aucun arrêt",
}
REGIMES = {
    "low": "bas",
    "held": "maintenus",
    "variable": "variables",
    "unknown": "inconnus",
}


def title(session):
    return f"{session['file']} · session {session['index']} · {session.get('craft') or 'Machine inconnue'} · {session.get('firmware') or 'Firmware inconnu'}"


class LoadWorker(QThread):
    loaded = Signal(object)

    def __init__(self, cache, sessions):
        super().__init__()
        self.cache = cache
        self.sessions = sessions
        self.errors = []

    def run(self):
        for session in self.sessions:
            try:
                self.loaded.emit(
                    load(self.cache, session, self.isInterruptionRequested)
                )
            except InterruptedError:
                break
            except (ValueError, OSError, sqlite3.Error, KeyError) as exc:
                self.errors.append(f"{session['file']} · {exc}")


class DistanceDialog(QDialog):
    def __init__(self, parent, origin, match):
        super().__init__(parent)
        self.setWindowTitle("Détail du classement · consignes avant arrêt")
        self.resize(920, 700)
        layout = QVBoxLayout(self)
        b = match.comparison.candidate
        info = label()
        n = sum(p.used for p in match.components)
        info.setText(
            f"Distance {match.distance:.5f} · moyenne de {n} écarts normalisés à poids égaux. Plus elle est faible, plus les entrées sont proches. Les critères optionnels doivent être connus pour toute la liste."
        )
        layout.addWidget(info)
        self.grid = table(["Critère", "Écart mesuré", "Normalisé", "Contribution"])
        lines = []
        for part in match.components:
            lines.append(
                [
                    CRITERIA[part.key],
                    f"{part.difference:.3f} {part.unit}"
                    if part.difference is not None
                    else "Inconnu",
                    f"{part.normalized:.5f}" if part.normalized is not None else "—",
                    f"{part.normalized / n:.5f}" if part.used else "Hors calcul",
                ]
            )
        fill(self.grid, lines)
        layout.addWidget(self.grid, 1)
        caption = label()
        caption.setText(
            "Source en turquoise · candidat en orange · axe principal orienté dans le sens du geste, axes secondaires signés en °/s, gaz en %. Aucun signal gyro."
        )
        layout.addWidget(caption)
        self.plot = Curves()
        names = [
            AXIS_NAMES[origin.identity.axis],
            *(
                name
                for axis, name in AXIS_NAMES.items()
                if axis != origin.identity.axis
            ),
            "Gaz %",
        ]
        self.plot.display(
            [
                Series(
                    GRID_US / 1000,
                    tuple(np.asarray(v) for v in stop.inputs.series),
                    COLORS[i],
                )
                for i, stop in enumerate((origin, b))
            ],
            names,
            "ms",
            "",
        )
        layout.addWidget(self.plot, 1)


class WitnessDialog(QDialog):
    pairs_changed = Signal()

    def __init__(
        self, parent, cache, session, event, sessions, *, ranges=None, axis=None
    ):
        super().__init__(parent)
        self.setWindowTitle("Trouver un geste similaire · Acro libre")
        self.resize(1100, 730)
        self.cache = cache
        self.session = session
        self.event = event
        self.ranges = ranges
        self.axis = axis
        self.worker = None
        self.pools = {}
        self.rows = []
        self.target = None
        self.others = []
        layout = QVBoxLayout(self)
        header = label()
        layout.addWidget(header)
        if ranges:
            header.setText(
                f"A · {title(session)} · {AXIS_NAMES[axis]} · Seul t₀ doit appartenir à la plage de chaque vol. Le contexte peut la dépasser."
            )
            self.origins = QComboBox()
            self.origins.currentIndexChanged.connect(self.choose_origin)
            layout.addWidget(self.origins)
        else:
            header.setText(
                f"Arrêt source · {title(session)} · {(event.at_us - session['first_us']) / 1e6:.3f} s · {AXIS_NAMES[event.axis]} · {event.direction * event.amplitude:+.0f} °/s · {event.duration_ms:.3f} ms"
                + (" · pic plafonné" if event.plateau else "")
            )
        self.sessions = QListWidget()
        self.sessions.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.sessions.setMaximumHeight(108)
        seen = {source(session)}
        for other in sessions:
            if (
                not other.get("frames")
                or not other.get("sha256")
                or source(other) in seen
            ):
                continue
            seen.add(source(other))
            self.others.append(other)
            self.sessions.addItem(QListWidgetItem(title(other)))
        self.sessions.setVisible(bool(self.others))
        if ranges:
            self.sessions.selectAll()
        self.sessions.itemSelectionChanged.connect(self.scope_changed)
        if self.others:
            hint = label()
            hint.setText(
                "Recherche dans les autres vols cochés. Désélectionner une session pour la retirer."
                if ranges
                else "La recherche commence dans ce vol. Sélectionner les autres sessions à inclure, même si le nom de la machine diffère."
            )
            layout.addWidget(hint)
        layout.addWidget(self.sessions)
        row = QHBoxLayout()
        self.confirm = QCheckBox(
            "Je confirme la même machine pour les sessions sélectionnées"
        )
        self.confirm.setVisible(bool(self.others))
        self.confirm.setEnabled(False)
        self.strict = QCheckBox("Mode strict")
        self.rejected = QCheckBox("Voir les refus")
        for box in (self.confirm, self.strict, self.rejected):
            row.addWidget(box)
            box.toggled.connect(self.refresh)
        layout.addLayout(row)
        self.status = label()
        layout.addWidget(self.status)
        self.grid = table(
            [
                "Rang",
                "Distance",
                "Session",
                "t₀ relatif (s)",
                "Axe",
                "Pic (°/s)",
                "Écart pic",
                "Écart durée",
                "Écart gaz",
                "Décision",
            ]
        )
        self.grid.currentCellChanged.connect(self.select)
        layout.addWidget(self.grid, 1)
        self.detail = label()
        layout.addWidget(self.detail)
        row = QHBoxLayout()
        self.open_button = QPushButton("Ouvrir dans Courbes")
        self.open_button.clicked.connect(self.open_stop)
        self.explain = QPushButton("Détail du classement…")
        self.explain.clicked.connect(self.show_distance)
        row.addWidget(self.explain)
        self.exclude = QPushButton("Écarter la paire")
        self.exclude.clicked.connect(self.toggle_pair)
        row.addWidget(self.exclude)
        self.compare_button = QPushButton("Comparer A/B…")
        self.compare_button.clicked.connect(self.compare_selected)
        row.addWidget(self.compare_button)
        self.settings = QPushButton("Différences de réglages…")
        self.settings.clicked.connect(self.show_settings)
        close = QPushButton("Fermer")
        close.clicked.connect(self.reject)
        row.addWidget(self.settings)
        row.addStretch()
        row.addWidget(self.open_button)
        row.addWidget(close)
        layout.addLayout(row)
        self.errors = []
        self.scope_changed()

    def selected_sessions(self):
        return [
            self.session,
            *(
                s
                for i, s in enumerate(self.others)
                if self.sessions.item(i).isSelected()
            ),
        ]

    def scope_changed(self):
        self.confirm.setChecked(False)
        selected = self.selected_sessions()
        self.confirm.setEnabled(len(selected) > 1)
        missing = [s for s in selected if source(s) not in self.pools]
        if missing and not self.worker:
            self.sessions.setEnabled(False)
            self.worker = LoadWorker(self.cache, missing)
            self.worker.loaded.connect(self.received)
            self.worker.finished.connect(self.complete)
            self.worker.start()
        self.refresh()

    def choose_origin(self):
        self.event = self.origins.currentData()
        self.refresh()

    def received(self, pool):
        key = source(pool.session)
        if self.ranges and not pool.reason:
            pick = self.ranges[key]
            stops = tuple(
                s
                for s in pool.stops
                if s.identity.axis == self.axis
                and pick.start_us
                <= s.identity.at_us - pool.session["first_us"]
                < pick.stop_us
            )
            pool = replace(pool, stops=stops, reason="" if stops else "outside")
            if key == source(self.session):
                for s in stops:
                    t = (s.identity.at_us - self.session["first_us"]) / 1e6
                    self.origins.addItem(
                        f"Arrêt A · {t:.6f} s · {s.identity.direction * s.peak:+.0f} °/s · {s.duration_ms:.2f} ms"
                        + (" · pic plafonné" if s.plateau else "")
                        + (" · exclu" if s.blocked else ""),
                        s,
                    )
        self.pools[key] = pool

    def complete(self):
        self.errors = self.worker.errors
        self.worker.deleteLater()
        self.worker = None
        self.sessions.setEnabled(True)
        self.refresh()

    def done(self, result):
        if self.worker:
            self.worker.requestInterruption()
            self.worker.wait()
        super().done(result)

    def refresh(self):
        self.grid.setRowCount(0)
        self.rows = []
        self.select(-1)
        if self.worker:
            self.status.setText("Lecture des consignes et des gaz…")
            return
        pools = [
            self.pools[source(s)]
            for s in self.selected_sessions()
            if source(s) in self.pools
        ]
        notes = [
            *self.errors,
            *(f"{p.session['file']} · {REASONS[p.reason]}" for p in pools if p.reason),
        ]
        if self.ranges:
            origin = self.event
            pools = [p for p in pools if source(p.session) != source(self.session)]
        else:
            origin = next(
                (
                    e
                    for p in pools
                    if source(p.session) == source(self.session)
                    for e in p.stops
                    if e.identity.axis == self.event.axis
                    and e.identity.anchor == self.event.anchor
                ),
                None,
            )
        if origin is None:
            self.status.setText("Arrêt source indisponible. " + " · ".join(notes))
            return
        if origin.gas_mean is not None:
            notes.insert(
                0,
                f"Source · gaz {REGIMES[origin.gas_state]} · moyenne sur 150 ms {origin.gas_mean:.2f} %",
            )
        else:
            notes.insert(0, "Source · gaz inconnus ou historique incomplet")
        try:
            flights = live_flights(self.cache, self.selected_sessions())
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.status.setText(f"Profils indisponibles · {exc}")
            return
        uid = flights[0].uid
        ambiguous = not uid and len({f.uid for f in flights if f.uid}) > 1
        confirmed = set()
        unknown = False
        for f in flights[1:]:
            if (uid and f.uid and uid != f.uid) or (ambiguous and f.uid):
                notes.append(
                    f"{f.log['file']} · profils distincts, vérifier les associations"
                )
            elif uid and uid == f.uid:
                confirmed.add(f.key)
            else:
                unknown = True
                if self.confirm.isChecked():
                    confirmed.add(f.key)
        self.confirm.setEnabled(unknown)
        if uid:
            notes.append(f"Profil source · {uid[:8]} · reconnaissance par identifiant")
        if self.ranges and origin.blocked:
            notes.append("Arrêt source exclu")
        self.origin = origin
        try:
            excluded = pair_exclusions(self.cache, origin)
        except (sqlite3.Error, OSError) as exc:
            self.status.setText(f"Exclusions indisponibles · {exc}")
            return
        self.ranking = rank(
            origin,
            pools,
            strict=self.strict.isChecked(),
            confirmed=confirmed,
            excluded=excluded,
        )
        counts = Counter(k for c in self.ranking.refused for k in c.refusals)
        valid = len(self.ranking.matches)
        total = valid + len(self.ranking.refused)
        self.rows = (
            list(self.ranking.refused)
            if self.rejected.isChecked()
            else [m.comparison for m in self.ranking.visible]
        )
        limits = [n / 2 if self.strict.isChecked() else n for n in LIMITS]
        mode = (
            "Refus par session"
            if self.rejected.isChecked()
            else f"Distance croissante · lignes affichées {len(self.rows)}"
        )
        text = f"{valid} / {total} admissibles · {mode} · seuils {limits[0]:g} %, {limits[1]:g} ms, {limits[2]:g} points"
        if not valid:
            text = "Aucun témoin admissible · " + text
        if counts:
            notes.append(" · ".join(f"{REASONS[k]} ({n})" for k, n in counts.items()))
        self.status.setText("\n".join([text, *notes]))
        lines = []
        for i, c in enumerate(self.rows):
            b = c.candidate
            s = self.pools[b.source].session
            verdict = (
                "Refus"
                if not c.eligible
                else "À vérifier"
                if origin.plateau or b.plateau
                else "Candidat"
            )
            lines.append(
                [
                    str(i + 1) if c.eligible else "—",
                    f"{self.ranking.visible[i].distance:.5f}" if c.eligible else "—",
                    f"{s['file']} · {s['index']}",
                    f"{(b.identity.at_us - s['first_us']) / 1e6:.3f}",
                    AXIS_NAMES[b.identity.axis],
                    f"{b.identity.direction * b.peak:+.1f}",
                    f"{c.peak_pct:.2f} %",
                    f"{c.duration_ms:.3f} ms",
                    "?" if c.gas_points is None else f"{c.gas_points:.2f} pts",
                    verdict,
                ]
            )
        fill(self.grid, lines)
        if lines:
            self.grid.selectRow(0)

    def select(self, row, *_):
        self.detail.clear()
        self.compare_button.setEnabled(
            row >= 0 and not HARD_REFUSALS.intersection(self.rows[row].refusals)
        )
        self.exclude.setEnabled(
            row >= 0
            and (self.rows[row].eligible or "pair_excluded" in self.rows[row].refusals)
        )
        self.explain.setEnabled(row >= 0 and self.rows[row].eligible)
        self.open_button.setEnabled(row >= 0)
        self.settings.setEnabled(
            row >= 0 and self.rows[row].candidate.source != source(self.session)
        )
        if row < 0:
            return
        c = self.rows[row]
        self.exclude.setText(
            "Réintégrer la paire"
            if "pair_excluded" in c.refusals
            else "Écarter la paire"
        )
        self.compare_button.setText(
            "Comparer A/B…" if c.eligible else "Comparer manuellement…"
        )
        b = c.candidate
        s = self.pools[b.source].session
        gas = "?" if b.gas_mean is None else f"{b.gas_mean:.2f} %"
        lines = [
            title(s),
            f"Retour {b.duration_ms:.3f} ms · gaz {REGIMES[b.gas_state]} · moyenne {gas} · profil PID non confirmé",
        ]
        if self.event.plateau or b.plateau:
            lines.append("Pic plafonné · la durée du retour est ambiguë.")
        if c.eligible:
            parts = self.ranking.visible[row].components
            context = []
            for p in parts[-2:]:
                a_value = getattr(self.origin.inputs, p.key)
                b_value = getattr(b.inputs, p.key)
                unknown = "inconnue" if p.key == "cell_v" else "inconnu"
                value = " → ".join(
                    f"{v:.2f} {p.unit}" if v is not None else unknown
                    for v in (a_value, b_value)
                )
                if a_value is None and b_value is None:
                    value = unknown
                context.append(
                    f"{CRITERIA[p.key]} {value}"
                    + (" (hors calcul)" if not p.used else "")
                )
            lines.append(" · ".join(context))
        if c.refusals:
            lines.append(" · ".join(REASONS[k] for k in c.refusals))
        self.detail.setText("\n".join(lines))

    def compare_selected(self):
        c = self.rows[self.grid.currentRow()]
        if HARD_REFUSALS.intersection(c.refusals):
            return
        sides = (
            (self.session, self.origin),
            (self.pools[c.candidate.source].session, c.candidate),
        )
        d = PairDialog(
            self, self.cache, sides, c.refusals, tuple(REASONS[k] for k in c.refusals)
        )
        d.exec()
        d.deleteLater()

    def toggle_pair(self):
        c = self.rows[self.grid.currentRow()]
        try:
            exclude_pair(self.cache, self.origin, c.candidate, c.eligible)
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.status.setText(f"Enregistrement impossible · {exc}")
            return
        self.pairs_changed.emit()
        self.refresh()

    def show_distance(self):
        d = DistanceDialog(
            self, self.origin, self.ranking.visible[self.grid.currentRow()]
        )
        d.exec()
        d.deleteLater()

    def show_settings(self):
        b = self.rows[self.grid.currentRow()].candidate
        if b.source == source(self.session):
            self.status.setText("Même session · les réglages enregistrés sont communs.")
            return
        try:
            flights = live_flights(
                self.cache, [self.session, self.pools[b.source].session]
            )
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        d = ConfigurationDialog(self, flights, flights[0])
        d.exec()
        d.deleteLater()

    def open_stop(self):
        b = self.rows[self.grid.currentRow()].candidate
        self.target = (self.pools[b.source].session, b)
        self.accept()

"""Browse eligible control inputs and inspect explicit refusals."""

import sqlite3
from collections import Counter

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..analysis.witnesses import LIMITS, load, search, source
from .maneuvers import table
from .response import label
from .stop_response import fill

AXIS_NAMES = {"roll": "Roulis", "pitch": "Tangage", "yaw": "Lacet"}
REASONS = {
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


def differences(a, b):
    if source(a) == source(b):
        return "Même session"
    diff = []
    for key, left in a["parameters"].items():
        right = b["parameters"].get(key, {})
        if (left["state"], left["value"]) != (right.get("state"), right.get("value")):
            values = [
                str(v["value"]) if v.get("value") is not None else v.get("state", "?")
                for v in (left, right)
            ]
            diff.append(f"{key} {' → '.join(values)}")
    return " · ".join(diff) or "Aucune différence parmi les paramètres décodés"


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


class WitnessDialog(QDialog):
    def __init__(self, parent, cache, session, event, sessions):
        super().__init__(parent)
        self.setWindowTitle("Trouver un geste similaire · Acro libre")
        self.resize(1100, 730)
        self.cache = cache
        self.session = session
        self.event = event
        self.worker = None
        self.pools = {}
        self.rows = []
        self.target = None
        self.others = []
        layout = QVBoxLayout(self)
        header = label()
        header.setText(
            f"Arrêt source · {title(session)} · {(event.at_us - session['first_us']) / 1e6:.3f} s · {AXIS_NAMES[event.axis]} · {event.direction * event.amplitude:+.0f} °/s · {event.duration_ms:.3f} ms"
            + (" · pic plafonné" if event.plateau else "")
        )
        layout.addWidget(header)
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
        self.sessions.itemSelectionChanged.connect(self.scope_changed)
        if self.others:
            hint = label()
            hint.setText(
                "La recherche commence dans ce vol. Sélectionner les autres sessions à inclure, même si le nom de la machine diffère."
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

    def received(self, pool):
        self.pools[source(pool.session)] = pool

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
        confirmed = set(self.pools) if self.confirm.isChecked() else set()
        results = [
            c
            for c in search(
                origin, pools, strict=self.strict.isChecked(), confirmed=confirmed
            )
            if "self" not in c.refusals
        ]
        counts = Counter(k for c in results for k in c.refusals)
        valid = sum(c.eligible for c in results)
        self.rows = [c for c in results if c.eligible != self.rejected.isChecked()]
        limits = [n / 2 if self.strict.isChecked() else n for n in LIMITS]
        text = f"{valid} / {len(results)} candidats admissibles · ordre chronologique par session · seuils {limits[0]:g} %, {limits[1]:g} ms, {limits[2]:g} points"
        if not valid:
            text = "Aucun témoin admissible · " + text
        if counts:
            notes.append(" · ".join(f"{REASONS[k]} ({n})" for k, n in counts.items()))
        self.status.setText("\n".join([text, *notes]))
        lines = []
        for c in self.rows:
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
        self.open_button.setEnabled(row >= 0)
        self.settings.setEnabled(row >= 0)
        if row < 0:
            return
        c = self.rows[row]
        b = c.candidate
        s = self.pools[b.source].session
        gas = "?" if b.gas_mean is None else f"{b.gas_mean:.2f} %"
        lines = [
            title(s),
            f"Retour {b.duration_ms:.3f} ms · gaz {REGIMES[b.gas_state]} · moyenne {gas} · profil PID non confirmé",
        ]
        if self.event.plateau or b.plateau:
            lines.append("Pic plafonné · la durée du retour est ambiguë.")
        if c.refusals:
            lines.append(" · ".join(REASONS[k] for k in c.refusals))
        self.detail.setText("\n".join(lines))

    def show_settings(self):
        from PySide6.QtWidgets import QPlainTextEdit

        b = self.rows[self.grid.currentRow()].candidate
        d = QDialog(self)
        d.setWindowTitle("Réglages décodés · source → candidat")
        d.resize(710, 430)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(
            differences(self.session, self.pools[b.source].session).replace(" · ", "\n")
        )
        QVBoxLayout(d).addWidget(text)
        d.exec()
        d.deleteLater()

    def open_stop(self):
        b = self.rows[self.grid.currentRow()].candidate
        self.target = (self.pools[b.source].session, b)
        self.accept()

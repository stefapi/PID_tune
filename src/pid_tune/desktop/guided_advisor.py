"""Guided checks on the active Acro session, backed by the existing Advisor plan."""

import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..analysis.diagnostics import filter_tests
from ..analysis.health import PRIORITIES
from .advisor import METRICS, RULE_NAMES, reason
from .events import NAMES
from .health import badge, card
from .navigation import caption
from .series import Series
from .stop_plot import StopPlot, number
from .welcome import paragraph

STATUS = {
    "recommended": ("À examiner", "warn"),
    "confirm": ("À confirmer", "warn"),
    "blocked": ("À revoir ensuite", "warn"),
    "optional": ("Facultatif", "blue"),
    "clear": ("Sans écart", "good"),
    "insufficient": ("Données insuffisantes", "neutral"),
    "pending": ("En attente", "neutral"),
}
COUNTS = {
    "rpm_classes": "plages de régime avec une vibration persistante",
    "complete_stops": "arrêts avec un rebond possible",
    "bins": "fréquences présentant un écart",
    "flagged_rises": "reprises déjà repérées avec un terme I mesurable",
}
ADVICE = {
    "notches.rpm": (
        "Harmoniques du filtre RPM",
        "Comparez les pics sur les trois axes et vérifiez le nombre de pôles déclaré.",
        "Des moteurs tournant à des vitesses proches peuvent produire le même pic.",
    ),
    "motors.low": (
        "Limite de sortie moteur",
        "Vérifiez si la commande atteint aussi sa limite pendant d’autres arrêts à gaz bas.",
        "À gaz coupés, une commande au minimum peut être normale.",
    ),
    "pid.stop": (
        "Gain P",
        "Comparez plusieurs arrêts similaires. Vérifiez la consigne et les limites moteur.",
        "Un mouvement sur un autre axe peut imiter un rebond. Le gain P seul ne suffit pas à en expliquer la cause.",
    ),
    "filters.gyro": (
        "Filtre gyro passe-bas 2",
        "Comparez le délai mesuré avec le bruit et les filtres actifs.",
        "Le décalage entre les signaux peut aussi contribuer au retard.",
    ),
    "filters.attenuation": (
        "Filtre gyro passe-bas 2",
        "Comparez les vibrations avant et après filtrage sur plusieurs passages.",
        "Une seule fréquence ne permet pas d’isoler l’effet de ce filtre.",
    ),
    "feedforward.attack": (
        "Feedforward",
        "Comparez le début de plusieurs gestes et la réponse du drone.",
        "Le lissage de la radio peut également modifier la commande.",
    ),
    "transients.relax": (
        "I-Term Relax",
        "Vérifiez les mouvements du manche et le terme I pendant la reprise des gaz.",
        "Les vibrations et les turbulences peuvent aussi expliquer le mouvement.",
    ),
    "yaw.feel": (
        "Réponse du lacet",
        "Précisez le comportement recherché dans les contrôles détaillés.",
        "La sensation de rotation dépend aussi du suivi réel de la commande.",
    ),
}


def name(key):
    rule, _, axis = key.partition("/")
    return (
        f"{RULE_NAMES.get(rule, 'Contrôle mécanique')} · {NAMES[axis]}"
        if axis in NAMES
        else "Contrôle préalable"
    )


def current(p):
    if p["state"] not in ("present", "zero", "disabled") or p["value"] is None:
        return "Non renseignée"
    unit = p["unit"] if p["unit"] in ("Hz", "%") else ""
    return f"{p['value']} {unit}".strip() + (
        " (désactivé)" if p["state"] == "disabled" else ""
    )


def target(plan, p, state):
    if state in ("confirm", "recommended") and p["state"] == "present":
        for row in plan.get("gains", {}).get("rows", ()):
            if (
                row["parameter"] == p["key"]
                and row["reason"] == "qualified"
                and row["current"] == p["value"]
                and (proposal := row["proposal"])
            ):
                return f"Essai {proposal['first_trial']} · plage {proposal['lower']} à {proposal['upper']}"
    if p["state"] == "present":
        for row in (
            *plan.get("gains", {}).get("rows", ()),
            *plan.get("filters", {}).get("stages", ()),
        ):
            h = row.get("hypothesis")
            if h and h["parameter"] == p["key"] and h["current"] == p["value"]:
                unit = " Hz" if h["unit"] == "Hz" else ""
                return f"Confiance faible · {h['value']}{unit} ({h['delta']:+d}) · non validé"
    return "Aucune cible validée"


class CaseStrip(QWidget):
    """Individual stop outcomes, or aggregate proportion for non-event checks."""

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.setFixedHeight(28)
        self.hits = []
        self.ratio = 0

    def show_cases(self, check, report):
        self.hits = [report["passages"][pid]["hit"] for pid in check["passage_ids"]]
        self.ratio = check["count"] / max(1, check["eligible"])
        self.setVisible(
            bool(check["eligible"])
            and check["basis"] in COUNTS
            and check["basis"] != "flagged_rises"
        )
        self.setToolTip(
            "Chaque barre correspond à un arrêt. Cliquez pour changer de passage."
            if self.hits
            else "Part des cas qui remplissent le critère."
        )
        self.setCursor(
            Qt.CursorShape.PointingHandCursor
            if self.hits
            else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def mousePressEvent(self, event):
        if self.hits and event.button() == Qt.MouseButton.LeftButton:
            index = int(event.position().x() * len(self.hits) / self.width())
            self.picker.setCurrentIndex(min(index, len(self.hits) - 1))

    def paintEvent(self, event):
        with QPainter(self) as painter:
            if not self.hits:
                painter.fillRect(0, 8, self.width(), 10, QColor("#35455c"))
                painter.fillRect(
                    0, 8, round(self.ratio * self.width()), 10, QColor("#ffb567")
                )
                return
            width = self.width() / len(self.hits)
            for i, hit in enumerate(self.hits):
                painter.fillRect(
                    round(i * width),
                    2,
                    max(1, int(width) - 4),
                    19,
                    QColor("#ffb567" if hit else "#465571"),
                )
                if i == self.picker.currentIndex():
                    painter.fillRect(
                        round(i * width),
                        24,
                        max(1, int(width) - 4),
                        3,
                        QColor("#8fbeff"),
                    )


class EvidencePlot(StopPlot):
    marker = None

    def tick_label(self, value):
        return f"{value:.0f} {self.unit}"

    def background_guides(self, p, left, width, start, end):
        if self.marker is not None and start <= self.marker <= end and end > start:
            x = int(left + width * (self.marker - start) / (end - start))
            p.fillRect(x - 2, 0, 4, self.height() - 26, QColor("#547ab0"))

    def show_measurement(self, results, check, proofs, passage):
        self.marker = None
        rule = check["rule_id"]
        axis = check["scope"]["axis"]
        orange = "#ffb567"
        blue = "#77afff"
        if passage:
            event = next(
                (
                    e
                    for e in results["events"][0].events
                    if e.axis == axis
                    and e.kind == "stop"
                    and e.anchor == passage["anchor"]
                ),
                None,
            )
            if event and event.response:
                r = event.response
                t = r.trace
                self.marker = 0
                if rule == "motors.low" and t.motors:
                    motors = np.stack(list(t.motors.values()))
                    self.display(
                        [
                            Series(t.time_ms, (motors.max(0),), orange),
                            Series(t.time_ms, (motors.min(0),), blue),
                        ],
                        ("Sortie %",),
                        "ms",
                        "",
                    )
                    return (
                        "Commandes moteur",
                        "Orange · maximum     Bleu · minimum     0 ms · retour au neutre",
                    )
                # Keep the native samples up to the exact endpoint used by measure().
                sl = (t.time_ms >= -100) & (t.time_ms < r.duration_ms)
                times = np.r_[t.time_ms[sl], r.duration_ms]
                gyro = event.direction * np.r_[t.gyro[sl], t.end_gyro]
                command = event.direction * np.r_[t.target[sl], t.end_target]
                peak = None
                if passage["hit"] and rule == "pid.stop" and r.inverse_ms is not None:
                    peak = (
                        r.inverse_ms,
                        -r.inverse_dps,
                        f"Pic inverse · {number(r.inverse_dps)} °/s",
                    )
                if np.isfinite(gyro).all() and np.isfinite(command).all():
                    self.stops(
                        [
                            Series(times, (gyro,), orange),
                            Series(times, (command,), blue, dashed=True),
                        ],
                        ("Drone", "Consigne"),
                        peak,
                    )
                    return ("Que se passe-t-il à l’arrêt ?", "")
                self.display([], (), "", "")
                return "", ""
        if "frequency" in proofs:
            report = results["diagnostics"][0]
            spec = report.spectra.get(axis)
            self.marker = proofs["frequency"]["value"]
            if spec and rule == "notches.rpm":
                finding = next(
                    (
                        c
                        for c in report.cards
                        if c.axis == axis
                        and c.family == "mechanical"
                        and c.rule == "h1"
                    ),
                    None,
                )
                if finding:
                    n = spec.windows
                    power = n.psd[finding.proofs[0].row]
                    self.display(
                        [
                            Series(
                                n.frequency,
                                (10 * np.log10(np.maximum(power, 1e-15)),),
                                orange,
                            )
                        ],
                        ("PSD · dB",),
                        "Hz",
                        "",
                    )
                    return (
                        "Où se trouve la vibration ?",
                        f"Spectre du gyroscope · repère à {self.marker:.1f} Hz sur le passage retenu".replace(
                            ".", ","
                        ),
                    )
            if spec and spec.pair and rule.startswith("filters."):
                key = "delay" if rule == "filters.gyro" else "attenuation"
                _, mask, values, unit, _ = next(
                    t for t in filter_tests(spec.pair) if t[0] == key
                )
                first, last = np.flatnonzero(mask)[[0, -1]]
                span = slice(first, last + 1)
                self.display(
                    [
                        Series(
                            spec.pair.frequency[span],
                            (np.where(mask, values, np.nan)[span],),
                            blue,
                        )
                    ],
                    (unit,),
                    "Hz",
                    "",
                )
                return (
                    "Effet du filtrage",
                    "Retard du signal selon la fréquence"
                    if key == "delay"
                    else "Réduction du bruit selon la fréquence",
                )
        self.display([], (), "", "")
        return "Que montre le vol ?", ""


class GuidedAdvisor(QScrollArea):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.panel = host.dashboard
        self.generation = -1
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(16)
        toolbar = QHBoxLayout()
        layout.addLayout(toolbar)
        self.position = caption("", "step")
        toolbar.addWidget(self.position)
        self.picker = QComboBox()
        self.picker.setObjectName("checkPicker")
        self.picker.setAccessibleName("Contrôle du Tuning Advisor")
        self.picker.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.picker.currentIndexChanged.connect(self.draw)
        toolbar.addWidget(self.picker, 1)
        self.actions = QHBoxLayout()
        toolbar.addLayout(self.actions)
        self.asymmetry = QPushButton("Comparer les deux sens")
        self.asymmetry.setToolTip(
            "Comparer les arrêts positifs et négatifs du vol actif en Acro libre"
        )
        self.asymmetry.clicked.connect(self.open_asymmetry)
        self.actions.addWidget(self.asymmetry)
        self.propwash = QPushButton("Propwash")
        self.propwash.setToolTip(
            "Examiner les oscillations après une variation de gaz en Acro libre"
        )
        self.propwash.clicked.connect(self.open_propwash)
        self.actions.addWidget(self.propwash)
        self.proofs = QPushButton("Voir les preuves…")
        self.proofs.clicked.connect(self.open_proofs)
        self.actions.addWidget(self.proofs)
        self.empty = paragraph("")
        layout.addWidget(self.empty)
        self.back = QPushButton("Revenir au bilan")
        self.back.clicked.connect(lambda: host.tabs.setCurrentWidget(host.summary))
        layout.addWidget(self.back, 0, Qt.AlignmentFlag.AlignLeft)
        self.content = QWidget()
        layout.addWidget(self.content, 1)
        sections = QVBoxLayout(self.content)
        sections.setContentsMargins(0, 0, 0, 0)
        sections.setSpacing(18)
        self.top = QHBoxLayout()
        self.top.setSpacing(18)
        sections.addLayout(self.top, 1)
        left = card(self.top, "", 5)
        self.title = left.itemAt(0).widget()
        self.legend = caption("", "muted")
        self.legend.setWordWrap(True)
        left.addWidget(self.legend)
        self.requirement = paragraph("")
        left.addWidget(self.requirement)
        self.plot = EvidencePlot()
        self.trace_bar = QWidget()
        self.trace_bar.setObjectName("traceBar")
        self.trace_bar.setStyleSheet("QWidget#traceBar {background:transparent;}")
        bar = QHBoxLayout(self.trace_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        for text, color in (("━  Drone", "#ffb567"), ("┄  Consigne", "#77afff")):
            tag = caption(text, "entryTitle")
            tag.setStyleSheet(f"color:{color}")
            bar.addWidget(tag)
        bar.addStretch()
        bar.addWidget(self.plot.zoom)
        left.addWidget(self.trace_bar)
        left.addWidget(self.plot, 1)
        self.time_label = caption(
            "Temps depuis le retour au neutre (ms) · Sens du geste positif", "muted"
        )
        self.time_label.setWordWrap(True)
        left.addWidget(self.time_label)
        self.explanation = paragraph("")
        left.addWidget(self.explanation)
        right = card(self.top, "", 3)
        self.status = right.itemAt(0).widget()
        self.status.setObjectName("healthTag")
        right.setAlignment(self.status, Qt.AlignmentFlag.AlignLeft)
        self.total = caption("", "pageTitle")
        right.addWidget(self.total)
        self.basis = paragraph("")
        right.addWidget(self.basis)
        self.stops = QComboBox()
        self.stops.setAccessibleName("Arrêt représenté")
        self.stops.currentIndexChanged.connect(self.trace)
        self.strip = CaseStrip(self.stops)
        right.addWidget(self.strip)
        right.addWidget(self.stops)
        self.metrics = paragraph("")
        right.addWidget(self.metrics)
        self.median = caption("", "entryTitle")
        self.median.setWordWrap(True)
        right.addWidget(self.median)
        self.reading = QPushButton("Comment lire ces mesures ?")
        self.reading.setObjectName("learn")
        self.reading.clicked.connect(self.explain_stops)
        right.addWidget(self.reading, 0, Qt.AlignmentFlag.AlignLeft)
        right.addStretch()
        self.confidence = caption("", "muted")
        self.confidence.setWordWrap(True)
        right.addWidget(self.confidence)
        sections.addWidget(caption("Que vérifier en premier ?", "cardTitle"))
        self.bottom = QHBoxLayout()
        self.bottom.setSpacing(16)
        sections.addLayout(self.bottom)
        parameter = card(self.bottom, "Réglage Betaflight", 1)
        self.parameter = paragraph("")
        self.value = caption("", "title")
        self.goal = paragraph("")
        for label in (self.parameter, self.value, self.goal):
            parameter.addWidget(label)
        parameter.addStretch()
        step = card(self.bottom, "Prochaine étape", 1)
        self.advice = paragraph("")
        step.addWidget(self.advice)
        self.parent_check = QPushButton("Voir le prérequis →")
        self.parent_check.clicked.connect(lambda: self.focus(self.parent_key))
        step.addWidget(self.parent_check, 0, Qt.AlignmentFlag.AlignLeft)
        step.addStretch()
        risk = card(self.bottom, "Autre explication possible", 1)
        self.risk = paragraph("")
        risk.addWidget(self.risk)
        risk.addStretch()
        self.panel.updated.connect(self.refresh)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.actions.setDirection(
            QHBoxLayout.Direction.TopToBottom
            if event.size().width() < 780
            else QHBoxLayout.Direction.LeftToRight
        )
        for row in (self.top, self.bottom):
            row.setDirection(
                QHBoxLayout.Direction.TopToBottom
                if event.size().width() < 865
                else QHBoxLayout.Direction.LeftToRight
            )

    def refresh(self):
        d = self.panel
        old = self.picker.currentData() if self.generation == d.generation else None
        if self.generation != d.generation:
            with QSignalBlocker(self.stops):
                self.stops.clear()
        self.generation = d.generation
        with QSignalBlocker(self.picker):
            self.picker.clear()
            for key, status in d.checks.items():
                self.picker.addItem(f"{name(key)}   ·   {STATUS[status][0]}", key)
            if old in d.checks:
                self.picker.setCurrentIndex(self.picker.findData(old))
        self.draw()

    def focus(self, key):
        if key in self.panel.checks:
            self.picker.setCurrentIndex(self.picker.findData(key))
            self.verticalScrollBar().setValue(0)

    def open_propwash(self):
        from .propwash import Propwash

        self.examine(Propwash)

    def open_asymmetry(self):
        from .asymmetry import Asymmetry

        self.examine(Asymmetry)

    def examine(self, dialog):
        session = self.host.explorer.session
        if session:
            check = self.panel.by_id.get(self.picker.currentData(), {})
            axis = check.get("scope", {}).get("axis")
            selection = dialog(self, self.host.cache, session, axis).run_analysis()
            if selection:
                self.host.guided_settings.from_evidence(*selection)

    def open_proofs(self):
        key = self.picker.currentData()
        if key:
            self.panel.open_check(key, self.stops.currentData())
        else:
            self.host.open_advisor()

    def settings(self):
        w = self.host
        key = self.picker.currentData()
        w.tabs.setCurrentWidget(w.settings)
        w.raw_settings.clearSelection()
        if key:
            w.guided_settings.focus(key)
            source = self.panel.by_id[key]["parameters"][0]["key"].split(".")[0]
            for i in range(w.raw_settings.rowCount()):
                if w.raw_settings.item(i, 0).text() == source:
                    w.raw_settings.selectRow(i)
                    w.raw_settings.scrollToItem(w.raw_settings.item(i, 0))
                    break

    def draw(self):
        d = self.panel
        key = self.picker.currentData()
        ready = key in d.checks
        self.content.setVisible(ready)
        self.empty.setVisible(not ready)
        self.back.setVisible(not ready)
        self.picker.setVisible(ready)
        self.propwash.setEnabled(bool(self.host.explorer.session))
        self.asymmetry.setEnabled(bool(self.host.explorer.session))
        self.proofs.setEnabled(
            not self.host.diagnostics.worker and "advisor" in d.results
        )
        if not ready:
            self.position.setText("TUNING ADVISOR")
            self.empty.setText(
                "Tous les contrôles sont masqués. Ouvrez les preuves pour les réafficher."
                if "advisor" in d.results
                else d.guidance()
            )
            self.plot.display([], (), "", "")
            return
        self.position.setText(
            f"CONTRÔLE {self.picker.currentIndex() + 1} / {self.picker.count()}"
        )
        report = d.results["advisor"][0]
        check = d.by_id[key]
        rule = check["rule_id"]
        state = d.checks[key]
        badge(self.status, *STATUS[state])
        title, advice, risk = ADVICE[rule]
        p = check["parameters"][0]
        self.parameter.setText(f"{title} · {p['key']}")
        self.value.setText("Actuel · " + current(p))
        self.goal.setText(target(report["plan"], p, state))
        self.risk.setText(risk)
        blockers = report["plan"]["checks"][key]["blocked_by"]
        self.parent_key = next((k for k in blockers if k in d.checks), None)
        self.parent_check.setVisible(bool(self.parent_key))
        if blockers:
            advice = "Vérifiez d’abord les points suivants.\n" + "\n".join(
                "• " + name(k) for k in blockers
            )
        elif state in ("insufficient", "pending"):
            advice = "Gardez le réglage actuel. " + {
                "no_excited_coherent_bin": "Comparez un autre vol où les deux signaux du gyroscope sont enregistrés.",
                "few_stops": "Enregistrez plusieurs arrêts comparables sur cet axe.",
                "pilot_objective_required": "Choisissez un objectif de lacet dans les preuves détaillées.",
                "missing_erpm": "Vérifiez que les régimes des moteurs sont enregistrés.",
            }.get(
                check["reason"], "Consultez les prérequis dans les preuves détaillées."
            )
        elif state == "clear":
            advice = "Aucune modification justifiée sur les cas évalués."
        self.advice.setText(advice)
        n = check["eligible"]
        self.total.setText(f"{check['count']} sur {n}" if n else "—")
        basis = COUNTS.get(check["basis"], "cas relevés parmi les cas évaluables")
        if rule == "motors.low":
            basis = "arrêts à gaz bas avec une commande en limite"
        if rule == "yaw.feel":
            basis = "intervalles radio évaluables"
        self.basis.setText(basis if n else "Aucun cas évaluable")
        self.confidence.setText(
            "Confiance dans la mesure · "
            + (
                "limitée"
                if check["observation_confidence"] == "limited"
                else "insuffisante"
            )
        )
        old_passage = self.stops.currentData()
        with QSignalBlocker(self.stops):
            self.stops.clear()
            for pid in check["passage_ids"]:
                event = report["passages"][pid]
                seconds = (
                    event["at_us"] - self.host.explorer.session["first_us"]
                ) / 1e6
                self.stops.addItem(
                    f"{seconds:.2f} s · ".replace(".", ",")
                    + ("critère présent" if event["hit"] else "critère absent"),
                    pid,
                )
            if old_passage in check["passage_ids"]:
                self.stops.setCurrentIndex(self.stops.findData(old_passage))
        self.stops.setVisible(bool(self.stops.count()))
        self.median.hide()
        self.reading.setVisible(rule == "pid.stop" and bool(n))
        if rule == "pid.stop" and n and "events" in d.results:
            anchors = {
                report["passages"][pid]["anchor"] for pid in check["passage_ids"]
            }
            ratios = [
                100 * e.response.inverse_dps / e.amplitude
                for e in d.results["events"][0].events
                if e.kind == "stop"
                and e.axis == check["scope"]["axis"]
                and e.anchor in anchors
                and e.response
                and e.response.complete
                and e.amplitude > 0
            ]
            if len(ratios) == n and np.isfinite(ratios).all():
                self.median.setText(
                    f"Pic inverse médian · {number(np.median(ratios))} % de la consigne"
                )
                self.median.show()
        self.strip.show_cases(check, report)
        self.trace()

    def explain_stops(self):
        QMessageBox.information(
            self,
            "Lire les arrêts",
            "Chaque barre représente un arrêt complet. Les barres orange signalent un mouvement inverse détecté sans commande opposée au pic.\n\n"
            "À 0 ms, la consigne revient au neutre. La zone teintée montre les 60 premières millisecondes. Sous zéro, le drone tourne dans le sens opposé au geste. Survolez la courbe ou utilisez les flèches pour lire les vitesses.\n\n"
            "Le pic inverse et l’erreur RMS décrivent l’arrêt sélectionné. Pour chaque arrêt complet, on divise le pic inverse par le pic de consigne. Le pourcentage affiché est la médiane de ces rapports, y compris les arrêts sans rebond détecté.\n\n"
            "Avant / Après utilise uniquement des arrêts appariés et une fenêtre plus courte. Ses chiffres peuvent donc différer.",
        )

    def trace(self):
        d = self.panel
        key = self.picker.currentData()
        check = d.by_id[key]
        report = d.results["advisor"][0]
        passage = report["passages"].get(self.stops.currentData())
        measures = (
            passage["measures"]
            if passage
            else [report["evidence"][k] for k in check["evidence_ids"]]
        )
        self.strip.update()
        self.metrics.setText(
            "\n".join(
                f"{METRICS[m['key']]} · {m['value']:.2f} {m['unit']}".replace(
                    ".", ","
                ).replace("deg/s", "°/s")
                for m in measures
            )
        )
        title, legend = self.plot.show_measurement(
            d.results, check, {m["key"]: m for m in measures}, passage
        )
        self.title.setText(title)
        self.legend.setText(legend)
        self.legend.setVisible(bool(legend))
        self.trace_bar.setVisible(bool(self.plot.names))
        self.time_label.setVisible(bool(self.plot.names))
        self.plot.setVisible(bool(self.plot.lines))
        self.requirement.setVisible(not self.plot.lines)
        if not self.plot.lines:
            rule_info = next(
                rule for rule in report["rules"] if rule["rule_id"] == check["rule_id"]
            )
            self.title.setText("Comment interpréter ce contrôle ?")
            self.requirement.setText(
                "Objectif · "
                + rule_info["benefit"]
                + "\n\nDonnées nécessaires · "
                + rule_info["required"]
            )
        rule = check["rule_id"]
        text = reason(check["reason"]) + "."
        if d.checks[key] in ("recommended", "confirm", "blocked"):
            text = PRIORITIES[rule][1]
        if passage and rule == "pid.stop":
            text = (
                "Le drone repart brièvement en sens inverse. Le repère indique le pic inverse après le retour du manche au neutre."
                if passage["hit"]
                else "Cet arrêt ne présente pas le critère de rebond. Comparez-le aux autres arrêts."
            )
        elif passage and rule == "motors.low":
            text = (
                "Une commande moteur atteint une limite sur cet arrêt."
                if passage["hit"]
                else "Aucune limite détectée sur cet arrêt."
            )
        self.explanation.setText(text)

"""Portable, script-free snapshot of the guided workspace."""

from html import escape
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage, QPainter

from .. import __version__
from ..analysis.witnesses import source
from ..blackbox.settings import AXES
from ..storage.exports import atomic_text
from .advisor import RULE_NAMES
from .before_after import METRICS
from .events import NAMES
from .flight_plan import setting_plan
from .guided_advisor import STATUS, name
from .setting_rows import advanced, filters, gains

STYLE = """
*{box-sizing:border-box}
html{scroll-padding-top:82px}
body{margin:0;background:#0b1019;color:#edf3ff;font:15px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
main,nav{max-width:1110px;margin:auto;padding:0 24px}
header{background:#101722;border-bottom:1px solid #263142;position:sticky;top:0;z-index:1}
nav{display:flex;align-items:center;gap:12px;min-height:68px}
nav strong{font-size:21px;margin-right:auto}
nav span,small,a{color:#8fbeff}
a{text-decoration:none;padding:8px 12px;border-radius:8px}
a:hover,a:focus{background:#1a3051}
section{margin:38px 0 52px}
h1,h2,h3,p,figure{margin:0}
h1,h2{font-size:29px;letter-spacing:-.7px;line-height:1.3}
h3{font-size:19px}
small{font-size:12px;letter-spacing:1px;font-weight:700;text-transform:uppercase}
p,figcaption,td,footer{color:#bfcee2;white-space:pre-line}
p,figcaption,h3{margin-top:7px}
article,.box,figure{background:#131c29;border:1px solid #283649;border-radius:16px;margin-top:16px;break-inside:avoid}
article,figure{padding:20px 24px}
.hero{background:linear-gradient(112deg,#16263e,#183356);border-color:#31517d}
.grid,.tiles{display:grid;grid-template-columns:1.55fr 1fr;gap:16px}
.grid>*{min-width:0}
.tiles{grid-template-columns:repeat(4,1fr)}
.tiles article{padding:16px}
.tiles strong{font-size:22px;display:block;margin:8px 0}
img{display:block;width:100%;margin-top:14px;border-radius:9px}
.box{padding:6px 16px;break-inside:auto}
table{width:100%;border-collapse:collapse;text-align:left}
th,td{padding:11px 8px;vertical-align:top}
th{font-size:13px;color:#aabbd2}
tr{break-inside:avoid}
tbody tr{border-top:1px solid #273547}
td:first-child{color:#e8eef8;font-weight:600}
.tag{display:inline-block;border-radius:7px;padding:3px 9px;font-size:13px;background:#222e40;color:#bdcde4;font-weight:600}
.warn{color:#ffc174;background:#392e25}.good{color:#4cdeba;background:#153633}.blue{color:#88baff;background:#21314b}
.notice{color:#ffc174}
footer{padding:18px 0 32px;border-top:1px solid #263142}
@media screen and (max-width:780px){
main,nav{padding:0 12px}nav{gap:4px;flex-wrap:wrap;padding-block:8px}nav strong{width:100%}a{padding:3px;font-size:13px}
header{position:static}.grid{grid-template-columns:1fr;gap:0}.tiles{grid-template-columns:repeat(2,1fr);gap:8px}
article,figure{padding:14px}.box{padding:4px}th,td{padding:8px 4px;font-size:13px}.tag{padding:3px;font-size:12px}
}
@media print{
@page{size:A4;margin:12mm}
header{position:static}nav{min-height:0}nav a{display:none}
body{background:white;font-size:10pt}body *{color:#172337!important;background:white!important}
article,figure,.box{border-color:#9aa8b8;margin-top:8px;padding:10px}
section{margin:16px 0}section+section{break-before:page}
h2,h3,small{break-after:avoid}
.grid{display:block}.tiles{grid-template-columns:repeat(4,1fr)}
.tiles article{padding:8px}.tiles strong{font-size:14pt}
th,td{padding:3px}.tag{padding:1px 5px;border:1px solid #8896a9}figure img{max-height:57mm;object-fit:contain}
#reglages,#diagnostic{font-size:9pt;line-height:1.28}
#reglages .box,#diagnostic .box{padding:2px 6px}
#reglages td,#reglages th,#reglages .tag{padding:1px 4px;font-size:9pt}
#reglages .hero h3,#reglages .hero p{margin-top:3px}
#comparaison{line-height:1.32}
footer{padding:6px 0;font-size:9pt}
#reglages h3,#diagnostic h3{font-size:12pt}
#diagnostic .grid{display:grid;grid-template-columns:1.25fr 1fr}
#diagnostic .box{break-inside:avoid}
#comparaison:has(>p:only-of-type):not(:has(article)){break-before:auto}
}
"""


def tag(text, tone="neutral"):
    return f'<span class="tag {escape(tone)}">{escape(text)}</span>'


def table(headings, rows):
    headers = "".join(f"<th>{escape(title)}</th>" for title in headings)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f'<div class="box"><table><thead><tr>{headers}</tr></thead><tbody>{body}</tbody></table></div>'


def graph(plot, title, legend):
    """Render a fresh copy at a fixed scale, independent of window size or cursor."""
    if not plot.lines:
        return ""
    view = type(plot)()
    view.resize(760, 280)
    if plot.names:
        view.stops(plot.lines, plot.names, plot.peak)
    else:
        view.display(plot.lines, plot.labels, plot.unit, "", plot.bounds)
        view.marker = plot.marker
    image = QImage(1520, 560, QImage.Format.Format_RGB32)
    with QPainter(image) as painter:
        painter.scale(2, 2)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(view.rect(), "#121d30")
        view.draw(painter)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ValueError("Impossible de produire le graphique.")
    data = bytes(buffer.data().toBase64()).decode("ascii")
    return f'<figure><strong>{escape(title)}</strong><img alt="{escape(title)}" src="data:image/png;base64,{data}"><figcaption>{escape(legend)}</figcaption></figure>'


def overview(w, s):
    h = w.dashboard.health
    rows = table(
        ("Bilan du vol", "Observation", "État"),
        ((escape(r.title), escape(r.detail), tag(r.status, r.tone)) for r in h.rows),
    )
    warning = escape(w.notes.text())
    stats = "".join(
        f"<article>{label}<strong>{escape(widget.text())}</strong></article>"
        for label, widget in zip(
            ("Durée", "Cadence", "Trames", "CHIRP"), w.stats, strict=True
        )
    )
    return f"""<section id="vue"><small>01 · Vue générale</small>
<h1>{escape(s.get("craft") or "Drone non identifié")}</h1>
<p>{escape(s["file"])} · Session {int(s["index"])} · {escape(s.get("firmware") or "Firmware inconnu")}</p>
<div class="tiles">{stats}</div><p>{escape(w.coverage.text())}</p><p>{escape(w.dashboard.guidance())}</p>
<p class="notice">{warning}</p>
<article class="hero"><small>{escape(h.kicker.text())}</small><h2>{escape(h.title.text())}</h2><p>{escape(h.description.text())}</p></article>
{rows}</section>"""


def diagnostic(w):
    d = w.dashboard
    g = w.guided_advisor
    key = g.picker.currentData()
    if key not in d.checks:
        return "<p>Aucun contrôle visible sur ce vol.</p>"
    legend = (
        "Orange · drone   /   Bleu · consigne. Temps depuis le retour au neutre en ms."
        if g.plot.names
        else g.legend.text()
    )
    chart = graph(g.plot, g.title.text(), legend)
    state, tone = STATUS[d.checks[key]]
    selected = escape(g.stops.currentText())
    median = "" if g.median.isHidden() else escape(g.median.text())

    def axis_state(rule, axis):
        state = d.checks.get(f"{rule}/{axis}")
        return tag(*STATUS[state]) if state else "—"

    rules = dict.fromkeys(k.partition("/")[0] for k in d.checks)
    rows = table(
        ("Contrôle", *(NAMES[a] for a in AXES)),
        (
            (escape(RULE_NAMES[rule]), *(axis_state(rule, a) for a in AXES))
            for rule in rules
        ),
    )
    return f"""<div class="grid"><div>{chart}<article><h3>{escape(name(key))}</h3>
<p>{escape(g.explanation.text() if chart else g.requirement.text())}</p></article></div>
<article>{tag(state, tone)}<h2>{escape(g.total.text())}</h2><p>{escape(g.basis.text())}</p>
<p>{selected}</p><p>{escape(g.metrics.text())}</p><p>{median}</p><p>{escape(g.confidence.text())}</p>
<h3>Prochaine étape</h3><p>{escape(g.advice.text())}</p>
<h3>Autre explication possible</h3><p>{escape(g.risk.text())}</p></article></div>
<h3>Contrôles visibles · {len(d.checks)}</h3>{rows}"""


def settings(w, s):
    view = w.guided_settings
    axis = view.axis.currentData()
    plan = w.dashboard.results.get("advisor", ({},))[0].get("plan", {})
    sections = []
    for title, build in (
        ("PID et Feedforward", gains),
        ("Filtres et RPM", filters),
        ("Gaz et moteurs", advanced),
    ):
        data = build(s, plan, axis)
        rows = table(
            ("Réglage", "Actuel", "Cible", "Décision"),
            (
                (
                    escape(row.label),
                    escape(row.current),
                    escape(row.target),
                    tag(row.decision, row.tone),
                )
                for row in data
            ),
        )
        sections.append(f"<h3>{title}</h3>{rows}")
    selected = view.grid.currentRow()
    if selected >= 0 and view.session is s:
        prep = setting_plan(
            s, axis, view.groups.currentIndex(), view.rows[selected], view.check
        )
        steps = "".join(
            f"<h3>{title}</h3><p>{escape(body)}</p>" for title, body in prep.steps
        )
        sections.append(
            f'<article class="hero"><small>Prochain vol</small><p>{escape(prep.source)}</p><h3>{escape(prep.decision)}</h3>{steps}</article>'
        )
    return f"""<h2>Réglages · {escape(NAMES[axis])}</h2>
<p>Valeurs du journal. Un tiret indique une valeur inconnue ou une cible non validée.</p>{"".join(sections)}"""


def comparison(w, s):
    panel = w.before_after
    sessions = panel.selected()
    if not panel.result or len(sessions) != 2 or source(s) not in map(source, sessions):
        return "<p>Aucune comparaison terminée impliquant ce vol. Importez deux journaux du même drone et comparez des gestes similaires.</p>"
    labels = []
    for letter, flight in zip("AB", sessions, strict=True):
        labels.append(
            f"<p>{letter} · {escape(flight['file'])} · Session {int(flight['index'])} · {escape(panel.tracked_value(flight))}</p>"
        )
    changes = escape(panel.changes.toolTip())
    tiles = []
    for (title, _), tile in zip(METRICS, panel.tiles, strict=True):
        tiles.append(
            f"<article>{escape(title)}<strong>{escape(tile.value.text())}</strong>{tag(tile.delta.text(), tile.delta.property('tone'))}<p>{escape(tile.previous.text())}</p></article>"
        )
    chart = graph(
        panel.plot,
        panel.pair.currentText() or "Réponse des deux vols",
        "Orange · A   /   Vert · B. Vitesse de rotation en °/s, temps depuis le retour au neutre en ms.",
    )
    return f"""<p>{escape(panel.hint())}</p><article>{"".join(labels)}<p>{escape(panel.changes.text().rstrip(" ›"))}</p><p>{changes}</p></article>
<div class="tiles">{"".join(tiles)}</div><div class="grid">{chart}<article><h3>{escape(panel.title.text())}</h3>
<p>{escape(panel.note.text())}</p><p class="notice">{escape(panel.warning.text())}</p></article></div>"""


def render(w):
    s = w.explorer.session
    if not s or w.worker or w.dashboard.pending or w.dashboard.worker:
        raise ValueError("Sélectionnez un vol et attendez la fin de son analyse.")
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>PID Tune · {escape(s["file"])}</title><style>{STYLE}</style></head>
<body><header><nav><strong>PID <span>Tune</span></strong>
<a href="#vue">Vue générale</a><a href="#diagnostic">Diagnostic</a><a href="#reglages">Réglages</a><a href="#comparaison">Avant / Après</a></nav></header>
<main>{overview(w, s)}
<section id="diagnostic"><small>02 · Tuning Advisor</small><h2>Diagnostic</h2>{diagnostic(w)}</section>
<section id="reglages"><small>03 · Betaflight</small>{settings(w, s)}</section>
<section id="comparaison"><small>04 · Comparaison</small><h2>Avant / Après</h2>{comparison(w, s)}</section>
<footer>PID Tune {escape(__version__)} · Analyse locale du vol libre hors CHIRP. Aucune commande envoyée au drone.</footer></main></body></html>"""


def write_html(target: Path, document: str):
    if target.suffix.lower() not in (".html", ".htm"):
        raise ValueError("Choisissez un fichier .html ou .htm.")
    with atomic_text(target) as stream:
        stream.write(document)

"""Explain a single peak omission without upgrading confidence."""

from pid_tune import i18n

from ..analysis.health import AXIS
from .effort import number


def trial_note(plan, key):
    return peak_note(plan.get("robustness", {}).get("targets", {}).get(key))


def peak_note(state):
    if state == "unchanged":
        return i18n.text(
            "Same suggestion without the peak. Confidence remains unchanged."
        )
    if state == "axis_changed":
        return i18n.text(
            "Same range without the peak, but a different axis drives the suggestion."
        )
    if state == "changed":
        return i18n.text(
            "The suggestion changes without the peak. Check another flight first."
        )
    if state == "absent":
        return i18n.text("No suggestion without the peak. Check another flight first.")
    if state == "untested":
        return i18n.text("Insufficient data to repeat the analysis without the peak.")
    return ""


def peak_summary(plan, check=None):
    test = plan.get("robustness", {})
    if test.get("status") != "replayed":
        return ""
    peak = test["peak"]
    tracking = peak["signal"] == "error"
    label = i18n.text("Tracking error") if tracking else "D"
    unit = " °/s" if tracking else ""
    seconds = i18n.decimal(f"{peak['time_s']:.3f}")
    lines = [
        f"Acro · {AXIS[peak['axis']]} · {label} · {i18n.text('Peak')} {seconds} s",
        i18n.text("{0} % of the signal energy in the excluded window.").format(
            number(peak["energy_pct"])
        ),
        f"RMS · {i18n.text('Full sample')} {number(peak['rms'])}{unit} → {i18n.text('Outside peak')} {number(peak['outside_rms'])}{unit}",
    ]
    if check in test["checks"]:
        lines.append(
            i18n.text(
                "This check changes without the peak. Check another flight first."
            )
        )
    return "\n".join(lines)

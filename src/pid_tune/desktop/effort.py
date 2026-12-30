"""One interpretation for guided settings, detailed controls and HTML."""

from pid_tune import i18n

RULES = {"pid.stop", "feedforward.attack", "filters.gyro", "filters.attenuation"}


def number(value):
    return i18n.decimal(f"{value:.2f}")


def review_text(review, *, details=False):
    if not review:
        return ""
    t = review["timing"]
    focus = review["focus"]
    if focus == "delay":
        advice = i18n.text(
            "Most of the error energy disappears after alignment. Check timing before increasing P or feedforward."
        )
    elif focus == "residual":
        advice = i18n.text(
            "Most of the error remains after alignment. Compare stops and motor margin before changing gains."
        )
    elif focus == "mixed":
        advice = i18n.text(
            "Both delay and residual error matter. Compare both on similar maneuvers."
        )
    else:
        reason = {"limit": i18n.text("Limit"), "weak": i18n.text("Weak input")}.get(
            focus, i18n.text("Insufficient data")
        )
        advice = (
            reason
            + " · "
            + i18n.text("Repeat with sustained commands before interpreting the delay.")
        )
    lines = ["Acro · " + i18n.text("Throttle") + " ≥ 15 %"]
    if focus in ("delay", "mixed", "residual"):
        lines.append(
            i18n.text("RMS before alignment")
            + f" {number(t['raw'])} °/s → {i18n.text('Residual RMS')} {number(t['residual'])} °/s"
        )
        lines.append(i18n.text("Apparent delay") + f" {number(t['lag_ms'])} ms")
    lines.append(advice)
    if details:
        lines.append(
            i18n.text("Full sample")
            + f" · {number(review['rms'])} °/s ({review['frames']})"
        )
        if t and focus in ("delay", "mixed", "residual"):
            lines.append(
                i18n.text("Error energy reduction")
                + f" {number(t['reduction_pct'])} % ({t['frames']} {i18n.text('Frames')})"
            )
        if review["d_rms"] is not None:
            lines.append(
                "D RMS · " + i18n.text("Raw value") + " " + number(review["d_rms"])
            )
        for key, label, unit in (
            ("d_band", "D", ""),
            ("gyro_band", i18n.text("Gyro"), " °/s"),
        ):
            if band := review[key]:
                lines.append(
                    f"{label} 80–300 Hz · P50 / P95 {number(band['median'])} / {number(band['p95'])}{unit} ({band['count']})"
                )
        if review["d_band"] and review["gyro_band"]:
            lines.append(
                i18n.text(
                    "When testing D or filters, check whether less noise costs more delay or rebound."
                )
            )
        if review["complete"]:
            lines.append(
                i18n.text("Possible rebounds / complete stops")
                + f" {review['rebounds']} / {review['complete']}"
            )
        if limits := review["motor_pct"]:
            lines.append(
                i18n.text("Motor limit")
                + f" · {i18n.text('Low')} / {i18n.text('High')} {number(limits[0])} / {number(limits[1])} %"
            )
    return " · ".join(lines)

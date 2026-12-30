"""Read-only pilot summary of a single Acro session. No new thresholds."""

from dataclasses import dataclass

from pid_tune import i18n

from ..blackbox.settings import AXES

AXIS = {
    "roll": i18n.text("roll"),
    "pitch": i18n.text("pitch"),
    "yaw": i18n.text("yaw"),
}
GROUPS = (
    (i18n.text("Rotation stops"), ("pid.stop",)),
    (
        i18n.text("Tracking and throttle rise"),
        ("feedforward.attack", "transients.relax"),
    ),
    (i18n.text("Vibrations"), ("notches.rpm",)),
    (i18n.text("Low-throttle motor margin"), ("motors.low",)),
    (i18n.text("Filtering"), ("filters.gyro", "filters.attenuation")),
)
PRIORITIES = {
    "notches.rpm": (
        i18n.text("Vibrations related to motor speed"),
        i18n.text(
            "A vibration follows the speed of the motors. Compare the axes before changing the filters. This signal does not indicate a defective motor."
        ),
    ),
    "motors.low": (
        i18n.text("A motor command reaches its limit"),
        i18n.text(
            "At low throttle, a motor reaches its limit during a stop. Compare similar stops before concluding that there is a lack of power."
        ),
    ),
    "pid.stop": (
        i18n.text("A possible rebound after a rotation"),
        i18n.text(
            "The drone goes back briefly in the opposite direction. Check the stick movement and the motor margin before adjusting PID gains."
        ),
    ),
    "filters.gyro": (
        i18n.text("Check gyro delay"),
        i18n.text(
            "The filtered signal appears delayed. Compare measurements before and after filtering to understand the cause."
        ),
    ),
    "filters.attenuation": (
        i18n.text("Vibration remains after filtering"),
        i18n.text(
            "Some frequencies are slightly attenuated. Check if this happens again before changing a filter."
        ),
    ),
    "feedforward.attack": (
        i18n.text("Check the initial response to stick input"),
        i18n.text(
            "The response differs from the setpoint when you move the stick. Compare the two across several maneuvers."
        ),
    ),
    "transients.relax": (
        i18n.text("Motion during throttle increases"),
        i18n.text(
            "The gyro shows movement as throttle rises. Check for simultaneous stick inputs."
        ),
    ),
}


@dataclass(frozen=True)
class Finding:
    title: str
    detail: str
    status: str
    tone: str = "neutral"
    # Either the exact check in the Advisor plan or a measurement in the expert grid.
    target: str | tuple[int, int] | None = None


def visible_checks(report, hidden):
    plan = report.get("plan", {})
    return {
        key: plan["checks"][key]["status"]
        for key in plan.get("order", ())
        if key not in hidden
    }


def priority(checks):
    return next(
        (key for key, state in checks.items() if state in ("recommended", "confirm")),
        None,
    )


def summary(results, checks, waiting):
    """Preserve the Advisor order. Never infer good health from missing evidence."""
    rows = []
    for title, rules in GROUPS:
        group = {
            key: state for key, state in checks.items() if key.split("/")[0] in rules
        }
        top = priority(group)
        blocked = next((k for k, v in group.items() if v == "blocked"), None)
        target = top or blocked or next(iter(group), None)
        if top:
            status, tone = i18n.text("To be considered"), "warn"
        elif blocked:
            status, tone = i18n.text("Check prerequisites"), "warn"
        elif len(group) == len(rules) * len(AXES) and all(
            v == "clear" for v in group.values()
        ):
            status, tone = i18n.text("No issues detected"), "good"
        elif waiting:
            status, tone = i18n.text("In progress"), "neutral"
        elif "clear" in group.values():
            status, tone = i18n.text("Partial", context="health"), "neutral"
        else:
            status, tone = i18n.text("Not assessed"), "neutral"
        detail = (
            i18n.text("Calculation in progress...")
            if waiting
            else i18n.text("Insufficient data to conclude.")
        )
        if top or blocked:
            rule, axis = target.split("/")
            message = {
                "pid.stop": i18n.text("Rebound possible at stop"),
                "notches.rpm": i18n.text("Vibration at motor speed"),
                "motors.low": i18n.text("Control limit achieved"),
                "filters.gyro": i18n.text("Apparent delay of the gyro"),
                "filters.attenuation": i18n.text("Low noise reduction"),
                "feedforward.attack": i18n.text("Deviation at beginning of movement"),
                "transients.relax": i18n.text("Agitation at throttle recovery"),
            }[rule]
            detail = i18n.text("{0} in {1}.").format(f"{message}", f"{AXIS[axis]}")
        elif "clear" in group.values():
            n = len({k.split("/")[1] for k, v in group.items() if v == "clear"})
            detail = i18n.text(
                "No issues found in the completed checks ({0} {1})."
            ).format(f"{n}", i18n.counted(n, "axis", "axes"))
            if tone == "neutral" and "filters.gyro" in rules:
                clear_rules = {
                    k.split("/")[0] for k, v in group.items() if v == "clear"
                }
                if clear_rules == {"filters.gyro"}:
                    detail = i18n.text(
                        "No unusual delay observed. Attenuation not assessed."
                    )
                elif clear_rules == {"filters.attenuation"}:
                    detail = i18n.text(
                        "Attenuation without observed deviation. Delay not assessed."
                    )
        if rules == ("pid.stop",) and "events" in results:
            counts = results["events"][1]
            axis = (
                target.split("/")[1]
                if top or blocked
                else max(AXES, key=lambda a: (counts[a].rebounds, counts[a].complete))
            )
            stop = counts[axis]
            if stop.complete:
                detail = i18n.text("{0} · {1} {2} out of {3} {4}.").format(
                    f"{AXIS[axis].capitalize()}",
                    f"{stop.rebounds}",
                    i18n.counted(
                        stop.rebounds, "possible rebound", "possible rebounds"
                    ),
                    f"{stop.complete}",
                    i18n.counted(stop.complete, "stop", "stops"),
                )
                if not (top or blocked):
                    target = (2, AXES.index(axis) + 1)
                    if stop.rebounds or tone == "neutral":
                        status, tone = i18n.text("Measured"), "blue"
            elif not (top or blocked):
                detail = i18n.text("No measurable full stop.")
        if (
            "feedforward.attack" in rules
            and not (top or blocked)
            and "tracking" in results
        ):
            axes = results["tracking"].axes
            measured = [i for i, a in enumerate(axes) if a.metrics is not None]
            if measured:
                i = max(measured, key=lambda j: axes[j].metrics.rms)
                rms = i18n.decimal(f"{axes[i].metrics.rms:.1f}")
                detail = i18n.text(
                    "Larger average deviation (RMS) in {0} · {1} °/s."
                ).format(f"{AXIS[AXES[i]]}", f"{rms}")
                status, tone, target = i18n.text("Measured"), "blue", (0, i + 1)
        rows.append(Finding(title, detail, status, tone, target))
    return rows

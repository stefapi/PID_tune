"""Adapt native Acro evidence without treating a missing measurement as zero."""

import numpy as np

from pid_tune import i18n

from ..analysis import diagnostics
from ..analysis.explorer import catalogue
from ..analysis.navigation import Selection
from ..blackbox.settings import AXES
from .rules import Observation, Proof


def link(data, axis, a, b, anchor, fields):
    available = catalogue(data.session)
    names = tuple(dict.fromkeys(k for k in fields if k in available))
    if not names or not any(
        lo <= a <= anchor < b <= hi for lo, hi in data.session["free_flight_ranges"]
    ):
        raise ValueError(i18n.text("Evidence out of selection"))
    return Selection(
        int(data.x[a]),
        int(data.x[b - 1]) + 1,
        (int(anchor),),
        AXES.index(axis),
        "Advisor",
        names,
    ).encode(data)


def paired(ref, method, *measures):
    return tuple(
        Proof(key, float(value), unit, ref, method) for key, value, unit in measures
    )


def stop_cases(axis, items, motor=False):
    cases = [
        e
        for e in items
        if e.axis == axis and e.kind == "stop" and e.response and e.response.complete
    ]
    if motor:
        cases = [
            e
            for e in cases
            if e.gas and e.gas.state == "low" and e.response.margin is not None
        ]
    return cases


def longest(e):
    return max((c.end_ms - c.start_ms for c in e.response.contacts), default=0)


def stop_proofs(data, e, motor):
    axis = e.axis
    i = AXES.index(axis)
    fields = [f"setpoint[{i}]", f"gyroADC[{i}]", "setpoint[3]"]
    if motor:
        fields.extend(["motorMargin", "vbatLatest"])
        if e.response.contacts:
            contact = max(e.response.contacts, key=lambda c: c.end_ms - c.start_ms)
            fields.extend(
                [contact.motor, contact.motor.replace("motorPercent", "eRPM")]
            )
        measures = (
            ("contact_ms", longest(e), "ms"),
            ("margin_percent", e.response.margin, "%"),
        )
    else:
        fields.extend([f"axisP[{i}]", f"axisD[{i}]", "motorMargin"])
        measures = (
            ("inverse_dps", e.response.inverse_dps, "deg/s"),
            ("error_rms", e.response.rms, "deg/s"),
        )
    ref = link(data, axis, *e.view, e.anchor, fields)
    return paired(ref, e.response.method, *measures)


def stop_hit(e, motor):
    return bool(e.response.contacts if motor else e.response.rebound)


def stops(data, axis, items, motor=False):
    cases = stop_cases(axis, items, motor)
    if not cases:
        return Observation(
            missing="no_low_stop_with_motors" if motor else "no_complete_stop"
        )
    hits = [e for e in cases if stop_hit(e, motor)]
    e = max(hits or cases, key=longest if motor else lambda e: e.response.inverse_dps)
    return Observation(
        len(hits),
        len(cases),
        "complete_stops",
        stop_proofs(data, e, motor),
        "few_stops",
        ("representative_stop",),
        not hits,
    )


def gyro(data, axis, spec, test):
    if not spec or not spec.pair:
        return Observation(missing="missing_gyro_pair")
    pair = spec.pair
    _, mask, values, unit, hit = next(
        t for t in diagnostics.filter_tests(pair) if t[0] == test
    )
    bins = np.flatnonzero(mask)
    if not len(bins):
        return Observation(
            missing="no_coherent_delay"
            if test == "delay"
            else "no_excited_coherent_bin"
        )
    worst = np.argmax if test == "delay" else np.argmin
    k = bins[worst(values[bins])]
    n = spec.windows
    row = pair.rows[np.argmax(n.psd[pair.rows, k])]
    a = int(n.starts[row])
    ref = link(
        data,
        axis,
        a,
        a + n.size,
        a + n.size // 2,
        [spec.source, f"gyroADC[{AXES.index(axis)}]"],
    )
    proofs = paired(
        ref,
        diagnostics.PROFILE,
        ("delay_ms" if test == "delay" else "attenuation_db", values[k], unit),
        ("coherence", pair.coherence[k], "ratio"),
        ("frequency", pair.frequency[k], "Hz"),
    )
    count = int(hit.sum())
    return Observation(
        count,
        len(bins),
        "bins",
        proofs,
        limits=("aggregate_transfer", "representative_window")
        + (("few_bins",) if len(bins) < 3 else ()),
        clean=not count,
    )


def harmonic(data, axis, spec, card):
    if not card:
        return Observation(
            missing="no_persistent_h1"
            if spec and spec.conditions.electrical
            else "missing_erpm"
        )
    p = card.proofs[0]
    ref = link(
        data, axis, p.first, p.stop, p.anchor, [spec.source, p.motor, "setpoint[3]"]
    )
    proofs = paired(
        ref,
        card.method,
        ("prominence_db", p.magnitude, "dB"),
        ("width_hz", p.width_hz, "Hz"),
        ("frequency", spec.windows.frequency[p.column], "Hz"),
    )
    return Observation(
        card.count,
        card.eligible,
        "rpm_classes",
        proofs,
        limits=("motor_identity_uncertain", "representative_window"),
    )


def rise(data, axis, card):
    if not card:
        return Observation(missing="no_qualified_rise")
    i = AXES.index(axis)
    name = f"axisI[{i}]"
    if name not in data.values:
        return Observation(missing="missing_i_term")
    samples = data.values[name]
    n = 2 * round(data.session["measured_hz"] / 8)
    valid = []
    for p in card.proofs:
        values = samples[p.anchor : p.anchor + n]
        if p.anchor + n <= p.stop and np.isfinite(values).all():
            valid.append((p, float(values[-1]) - float(values[0])))
    if not valid:
        return Observation(missing="incomplete_i_term")
    p, delta = max(valid, key=lambda item: abs(item[1]))
    ref = link(
        data,
        axis,
        p.first,
        p.stop,
        p.anchor,
        [name, "setpoint[3]", f"gyroADC[{i}]", f"setpoint[{i}]"],
    )
    proofs = paired(
        ref,
        card.method,
        ("i_delta", delta, "raw"),
        ("gyro_power", p.magnitude, "(deg/s)²"),
    )
    return Observation(
        len(valid),
        card.count,
        "flagged_rises",
        proofs,
        limits=("no_causal_attribution",),
    )


def tracking_input(data, result, radio=False):
    target = "radio" if radio else "F"
    item = next((v for v in result.evidence if v.target == target), None)
    if item is None:
        return Observation(missing="missing_tracking", limits=result.blockers)
    m = item.primary
    if (
        not item.paired
        or not m.count
        or (not radio and any(k.startswith("term_") for k in item.limits))
    ):
        return Observation(
            missing="missing_rc_changes" if radio else "missing_active_f_or_attack",
            limits=item.limits,
        )
    if not radio:
        # The two aggregate medians may have different supports. Inspect one
        # actual attack with a nonzero measured F and its own tracking error.
        attacks = [
            g
            for g in result.contributions.gestures
            if g.kind == "attack" and g.f_peak is not None and g.f_peak != 0
        ]
        if not attacks:
            return Observation(missing="no_active_f_at_attack", limits=item.limits)
        g = max(attacks, key=lambda g: abs(g.f_peak))
        ref = link(
            data,
            result.axis,
            g.span.first,
            g.span.stop,
            g.span.stop - 1,
            (*m.fields, f"rcCommand[{AXES.index(result.axis)}]"),
        )
        proofs = paired(
            ref,
            result.contributions.method,
            ("f_peak", g.f_peak, "raw"),
            ("attack_error", g.error_mean, "deg/s"),
        )
        return Observation(
            len(attacks),
            m.eligible,
            m.basis,
            proofs,
            limits=(*item.limits, "representative_attack"),
        )
    proofs = []
    for measure in (m, item.counterpart):
        a, b = map(int, measure.ranges[measure.nearest or 0])
        ref = link(data, result.axis, a, b, a, (*m.fields, *item.counterpart.fields))
        proofs.append(
            Proof(measure.key, float(measure.value), measure.unit, ref, item.method)
        )
    return Observation(
        m.count,
        m.eligible,
        m.basis,
        tuple(proofs),
        limits=(*item.limits, "representative_interval"),
    )

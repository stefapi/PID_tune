"""Static ranges are simulation domains, not validated tuning recommendations."""

from dataclasses import replace

import numpy as np
import pytest

from pid_tune.advisor.filters import analyze, coverage, envelope
from pid_tune.analysis.chain import Stage
from pid_tune.analysis.trial import theoretical
from pid_tune.blackbox.settings import resolve


@pytest.mark.parametrize("kind", ["PT1", "PT2", "PT3"])
@pytest.mark.parametrize(
    "goal", [{}, {"reduction_db": 0.1, "peak_hz": 156.5}, {"advance_ms": 0.01}]
)
def test_exact_steps_against_independent_f20_grid(kind, goal):
    s = Stage("dterm_lpf2", "D", kind, True, "", (), 1000, 120)
    hz = np.array([0, 156.5, 300, 500])
    base, _, delay = theoretical(s, hz)
    accepted = []
    for v in range(1, 500):
        atten, _, d = theoretical(replace(s, cutoff=v), hz)
        if d[0] - delay[0] > 0.1 or max(base - atten) > 0.5:
            continue
        if "reduction_db" in goal and atten[1] - base[1] < goal["reduction_db"]:
            continue
        if "advance_ms" in goal and delay[0] - d[0] < goal["advance_ms"]:
            continue
        accepted.append(v)
    sim = envelope(s, **goal)
    assert accepted == list(range(sim["lower"], sim["upper"] + 1))
    assert sim["delta_lower"] == accepted[0] - 120
    assert sim["delta_upper"] == accepted[-1] - 120


def test_rejections():
    s = Stage("gyro_lpf2", "G", "PT1", True, "", (), 8000, 800)
    assert envelope(s, 0, 0)["lower"] == envelope(s, 0, 0)["upper"] == 800
    assert envelope(s, 0, 0, advance_ms=0.01) is None
    assert envelope(s, peak_hz=250, reduction_db=100) is None
    for changes in (
        {"rate": None},
        {"kind": "Biquad"},
        {"cutoff": 4000},
        {"enabled": False},
    ):
        with pytest.raises(ValueError):
            envelope(replace(s, **changes))
    for options in (
        {"delay_ms": float("nan")},
        {"loss_db": -1},
        {"peak_hz": 4000, "reduction_db": 1},
    ):
        with pytest.raises(ValueError):
            envelope(s, **options)


def test_unknown_clock_and_decimated_inlet():
    s = {
        "family": "2025.12.x",
        "firmware": "Betaflight 2025.12.0-beta (9d3558c3f) FC",
        "nominal_hz": 2000,
        "measured_hz": 2000,
        "capabilities": {"clock_valid": True},
        "free_flight_ranges": [[0, 1000]],
        "fields": {},
    }

    def params(**extra):
        return resolve(
            {
                "gyro_lpf2_static_hz": "800",
                "gyro_lpf2_type": "0",
                "pid_process_denom": "2",
                "dterm_lpf1_dyn_hz": "90,180",
                "dterm_lpf1_type": "0",
                **extra,
            },
            s["family"],
        )

    s["parameters"] = params()
    assert analyze(s, {})["stages"][1]["reason"] == "unknown_rate"
    s["parameters"] = params(looptime="125")
    r = analyze(s, {})
    g = r["stages"][1]
    assert g["rate_hz"] == 8000 and g["simulation"] and not g["proposal"]
    assert all(not e["field"] for e in g["replay"].values())
    assert r["stages"][2]["reason"] == "dynamic"
    assert analyze(dict(s, firmware="unknown"), {})["reason"] == "unsupported_firmware"
    assert analyze(dict(s, free_flight_ranges=[]), {})["reason"] == "no_free_flight"
    s["capabilities"]["clock_valid"] = False
    assert analyze(s, {})["reason"] == "invalid_clock"


def test_representative_bin_is_not_proof_of_attenuation():
    params = {
        "rpm_filter_harmonics": 2,
        "rpm_filter_weights": {"1": 100, "2": 0},
        "rpm_filter_min_hz": 100,
        "rpm_filter_fade_range_hz": 50,
        "dshot_bidir": 1,
        "dyn_notch_count": 2,
        "dyn_notch_min_hz": 90,
        "dyn_notch_max_hz": 400,
    }

    def check(rule, hz):
        return coverage({"rule": rule, "frequency_hz": hz}, params, 1000)

    assert [check("h1", f) for f in (80, 110, 150, 481)] == [
        "below_min",
        "fade",
        "configured_rank",
        "above_max",
    ]
    assert check("h2", 200) == check("h3", 200) == "uncovered_rank"
    assert check("h0", 400) == "in_band" and check("h0", 401) == "outside_band"
    params["dshot_bidir"] = 0
    assert check("h1", 200) == "disabled"


def filter_case(kind=0, bounds="90,180", gas=75, classes=3, power=1):
    from pid_tune.advisor.hypotheses import suggest

    s = {
        "family": "2025.12.x",
        "firmware": "Betaflight 2025.12.0-beta (9d3558c3f) FC",
        "nominal_hz": 2000,
        "measured_hz": 2000,
        "capabilities": {"clock_valid": True},
        "fields": {},
        "free_flight_ranges": [[0, 5000]],
    }
    s["parameters"] = resolve(
        {
            "looptime": "125",
            "pid_process_denom": "2",
            "gyro_lpf2_static_hz": "800",
            "gyro_lpf2_type": str(kind),
            "dterm_lpf1_dyn_hz": bounds,
            "dterm_lpf1_type": str(kind),
        },
        s["family"],
    )
    context = {
        axis: {
            "peaks": [
                {
                    "frequency_hz": freq,
                    "prominence_db": prominence,
                    "classes": classes,
                    "min_throttle_percent": gas,
                    "reference": axis,
                    "rule": "h0",
                    "motor": None,
                    "width_hz": 8,
                }
            ],
            "gains": {"readings": {"d_power": {"value": power, "count": 3}}},
        }
        for axis, freq, prominence in (("roll", 160, 8), ("pitch", 420, 12))
    }
    plan = {
        "filters": analyze(s, context),
        "gains": {"rows": []},
        "checks": {},
        "synthesis": {"conflicts": [], "proposals": []},
    }
    suggest(s, context, plan)
    return s, context, plan


@pytest.mark.parametrize("kind", [0, 2, 3])
def test_shared_ranges_match_discrete_response(kind):
    from pid_tune.analysis.chain import chain

    s, _, plan = filter_case(kind)
    stages = {stage.key: stage for stage in chain(s).stages}
    for row in plan["filters"]["stages"][1:3]:
        h = row["hypothesis"]
        assert not row["proposal"] and h["confidence"] == "low"
        assert h["axes"] == ["roll", "pitch", "yaw"]
        assert h["lower"] == h["value"] < h["current"]
        e = h["evidence"]
        assert [p["reference"] for p in e["peaks"]] == ["pitch", "roll"]
        stage = replace(stages[row["stage"]], cutoff=h["current"])
        hz = np.array([0, 420, 160])
        base, _, delay = theoretical(stage, hz)

        def change(value, stage=stage, hz=hz, base=base, delay=delay):
            attenuation, _, d = theoretical(replace(stage, cutoff=value), hz)
            return attenuation[1:] - base[1:], d[0] - delay[0]

        goal = np.maximum(0.01, change(h["lower"])[0] / 2)
        expected = [
            v
            for v in range(h["current"] - round(0.05 * h["current"]), h["current"])
            if change(v)[1] <= 0.1 and np.all(change(v)[0] >= goal)
        ]
        assert expected == list(range(h["lower"], h["upper"] + 1))
        for end, delay_key in (("lower", "delay_ms"), ("upper", "upper_delay_ms")):
            gain, extra = change(h[end])
            assert gain == pytest.approx(
                [p[end + "_attenuation_db"] for p in e["peaks"]]
            )
            assert e[delay_key] == pytest.approx(extra)
    assert h["parameter"] == "dterm_lpf1_dyn_hz.max"
    assert row["simulation"] is None and not row["replay"]
    assert not plan["synthesis"]["proposals"]


@pytest.mark.parametrize(
    "options",
    [
        {"gas": None},
        {"gas": 69.9},
        {"classes": 1},
        {"power": 0},
        {"bounds": "179,180"},
        {"bounds": "90,2000"},
        {"bounds": "180,180"},
        {"kind": 1},
    ],
)
def test_no_unsupported_dynamic_trial(options):
    _, _, plan = filter_case(**options)
    assert "hypothesis" not in plan["filters"]["stages"][2]


def test_dynamic_filter_display_and_stale_settings():
    pytest.importorskip("PySide6.QtWidgets")
    from pid_tune.desktop.filter_advisor import trial_text
    from pid_tune.desktop.setting_rows import filters

    s, _, plan = filter_case()
    h = plan["filters"]["stages"][2]["hypothesis"]
    for axis in ("roll", "pitch", "yaw"):
        row = list(filters(s, plan, axis))[2]
        assert row.dynamic and row.exploratory and row.target == "max. 171 Hz"
        assert "90 Hz" in row.why and "171–175 Hz" in trial_text(h)
    stale, _, _ = filter_case(bounds="95,180")
    assert list(filters(stale, plan, "roll"))[2].target == "—"
    h["upper"] = 185
    assert list(filters(s, plan, "roll"))[2].target == "—"

from types import SimpleNamespace

from pid_tune.analysis.dashboard import Stops
from pid_tune.analysis.health import priority, summary, visible_checks
from pid_tune.blackbox.settings import AXES


def test_health_preserves_order_and_masks_without_promoting_blocked_checks():
    order = ["notches.rpm/roll", "motors.low/pitch", "pid.stop/roll", "yaw.feel/yaw"]
    checks = dict(
        zip(order, ["recommended", "recommended", "blocked", "optional"], strict=True)
    )
    report = {
        "plan": {
            "order": order,
            "checks": {k: {"status": v} for k, v in checks.items()},
        }
    }
    assert priority(visible_checks(report, set())) == order[0]
    visible = visible_checks(report, {order[0]})
    assert priority(visible) == order[1]
    stops, _, rpm, motors, _ = summary({}, visible, False)
    assert stops.status == "Check prerequisites" and stops.target == order[2]
    assert rpm.target is None and rpm.status == "Not assessed"
    assert motors.target == order[1]
    assert priority(visible_checks(report, set(order[:2]))) is None


def test_incomplete_coverage_never_turns_green():
    checks = {f"filters.gyro/{axis}": "clear" for axis in AXES}
    row = summary({}, checks, False)[4]
    assert row.status == "Partial" and "Attenuation not assessed" in row.detail
    checks.update({f"filters.attenuation/{axis}": "clear" for axis in AXES})
    assert summary({}, checks, False)[4].tone == "good"
    checks["filters.gyro/yaw"] = "insufficient"
    assert summary({}, checks, False)[4].tone != "good"
    assert all(r.status == "In progress" for r in summary({}, {}, True))
    assert all(r.tone == "neutral" for r in summary({}, {}, False))


def test_measurements_link_to_the_axis_shown():
    counts = {axis: Stops(0, 0, 0, None) for axis in AXES}
    counts["pitch"] = Stops(6, 5, 2, 100)
    tracking = SimpleNamespace(
        axes=[
            SimpleNamespace(metrics=SimpleNamespace(rms=v) if v else None)
            for v in (1, None, 3.8)
        ]
    )
    results = {"events": (None, counts, 0), "tracking": tracking}
    stops, follow, *_ = summary(results, {}, False)
    assert stops.target == (2, 2) and "2 possible rebounds out of 5" in stops.detail
    assert follow.target == (0, 3) and "yaw" in follow.detail
    assert stops.tone == follow.tone == "blue"

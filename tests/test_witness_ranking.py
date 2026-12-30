from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from pid_tune.analysis.witness_inputs import Inputs, extract, optional_channels
from pid_tune.analysis.witness_ranking import rank
from pid_tune.analysis.witnesses import Pool, Stop, load
from pid_tune.storage.annotations import Identity


def stop(i, **kwargs):
    signal = np.zeros((4, 151))
    signal[0] = np.linspace(500, 0, 151)
    signal[3] = 25
    return Stop(
        ("flight", 0),
        Identity("test", "stop", "roll", i * 1000000, i * 1000, 1),
        (i * 1000 - 300, i * 1000 + 500),
        500,
        150,
        25,
        "held",
        False,
        False,
        True,
        Inputs(tuple(map(tuple, signal)), **kwargs),
    )


def ranking(a, *others, strict=False):
    p = Pool({"sha256": "flight", "offset": 0}, (a, *others))
    return rank(a, [p], strict=strict)


def test_ties_strict_limits_and_top_five():
    a = stop(1)
    other = [stop(i) for i in range(9, 1, -1)]
    weak = replace(stop(10), peak=420)
    invalid = replace(stop(11), inputs=Inputs(missing=("missing_yaw",)))
    r = ranking(a, *other, weak, invalid)
    assert len(r.matches) == 9
    assert [m.comparison.candidate.identity.anchor for m in r.visible] == [
        2000,
        3000,
        4000,
        5000,
        6000,
    ]
    assert r == ranking(a, *reversed(other), weak, invalid)
    assert r.refused[0].refusals == ("missing_yaw",)
    assert len(ranking(a, *other, weak, strict=True).matches) == 8


def test_optional_context_uniform_across_entire_pool():
    a = stop(1, motor_hz=100, cell_v=4)
    b = stop(2, motor_hz=200, cell_v=3)
    m = ranking(a, b).matches[0]
    assert m.distance == pytest.approx((0.5 + 0.25) / 8)
    assert m.distance == ranking(b, a).matches[0].distance
    incomplete = stop(8, cell_v=4)
    r = ranking(
        a, b, *(stop(i, cell_v=4, motor_hz=100) for i in range(3, 8)), incomplete
    )
    assert len(r.visible) == 5
    assert all(not x.components[-2].used for x in r.matches)
    assert r.matches[-1].components[-2].difference == 100
    assert r.matches[-1].distance == pytest.approx(0.25 / 7)
    assert ranking(a, b, replace(incomplete, blocked=True)).matches[0] == m
    assert ranking(stop(1), b).matches[0].distance == 0


@pytest.mark.parametrize(
    "row,expected",
    [(0, {"shape", "slope"}), (1, {"pitch"}), (2, {"yaw"}), (3, {"gas"})],
)
def test_component_isolation_and_no_time_warp(row, expected):
    a, b = stop(1), stop(2)
    signals = np.array(b.inputs.series)
    signals[row, 65:80] += 10
    b = replace(b, inputs=replace(b.inputs, series=tuple(map(tuple, signals))))
    m = ranking(a, b).matches[0]
    assert {c.key for c in m.components if c.normalized} == expected
    assert m.distance == ranking(b, a).matches[0].distance > 0
    assert m.distance == pytest.approx(
        sum(p.normalized for p in m.components if p.used) / 6
    )


@pytest.mark.parametrize("dt", [250, 500, 1000])
def test_cadence_orientation_and_pre_context_only(dt):
    session = {
        "parameters": {"motor_poles": {"value": 14}, "dshot_bidir": {"value": 1}},
        "fields": {"vbatLatest": {"unit": "V"}, "eRPM[0]": {"unit": "raw_eRPM"}},
        "capabilities": {
            "conversions": {"motorHz[0]": {"source": "eRPM[0]", "unit": "Hz"}}
        },
    }
    assert optional_channels(session) == ["motorHz[0]"]
    partial = session | {"fields": session["fields"] | {"motor[1]": {}}}
    assert optional_channels(partial) == []
    session["cell_count"] = 4
    assert optional_channels(session) == ["motorHz[0]", "vbatLatest"]
    time = np.arange(0, 400000, dt)
    event = SimpleNamespace(
        at_us=300000,
        anchor=300000 // dt,
        view=(0, len(time)),
        direction=-1,
        axis="roll",
    )
    data = SimpleNamespace(
        time=time,
        values={
            "motorHz[0]": np.where(time < 150000, 100, 200),
            "vbatLatest": np.where(time < 150000, 16, 14),
        },
    )
    commands = {
        "roll": (time - 300000) / 1000,
        "pitch": 0 * time,
        "yaw": time * 0 + 42,
    }

    def read():
        return extract(
            session,
            data,
            event,
            commands,
            time * 0 + 25,
            optional_channels(session),
        )

    profile = read()
    assert profile.motor_hz == 100 and profile.cell_v == 4
    assert profile.series[0] == tuple(range(150, -1, -1))
    assert profile.series[2] == (42,) * 151
    data.values["motorHz[0]"][100000 // dt] = 0
    assert read().motor_hz is None
    session["fields"]["vbatLatest"]["unit"] = "raw"
    assert read().cell_v is None
    session["fields"]["vbatLatest"]["unit"] = "V"


def test_rank_order_blind_to_gyro(tmp_path, monkeypatch):
    time = np.arange(4500) * 1000
    channels = {f"setpoint[{i}]": np.zeros(len(time)) for i in range(4)}
    channels["gyroADC[0]"] = np.ones(len(time))
    for i in range(4):
        k = 300 + i * 1000
        channels["setpoint[0]"][k - 100 : k] = 500
        channels["setpoint[1]"][k - 100 : k] = [20, 50, 21, 15][i]

    def traces(path, session, names):
        assert all("gyro" not in name for name in names)
        return SimpleNamespace(
            time=time,
            channels={k: SimpleNamespace(unit="deg/s") for k in names},
            values={k: channels[k] for k in names},
        )

    monkeypatch.setattr("pid_tune.analysis.witnesses.Traces", traces)
    s = {
        "sha256": "flight",
        "offset": 0,
        "arrow": "test",
        "free_flight_ranges": [(0, len(time))],
        "capabilities": {"clock_valid": True, "mixer_throttle": True},
    }

    def run():
        p = load(tmp_path, s)
        return rank(p.stops[0], [p])

    before = run()
    assert [m.comparison.candidate.identity.anchor for m in before.matches] == [
        2300,
        3300,
        1300,
    ]
    channels["gyroADC[0]"] = np.random.default_rng(1).normal(size=len(time)) * 1000
    assert run() == before


def test_blind_witness_sheet(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from review_witnesses import score, sheet

    a, b, c, d, e, f = map(stop, range(6))
    pairs = [(5, a, c), (1, d, e), (1, a, b), (5, d, f)]
    blank = sheet(pairs)
    assert set(blank) == {"sample", "ratings", "reviewer"}
    assert blank["ratings"] == [""] * 4
    ratings = ["different", "uncertain", "comparable", "comparable"]
    review = dict(blank, reviewer="reader", ratings=ratings)
    result = score(pairs, review)
    assert result["only_first"] == 1 and result["only_fifth"] == 0
    assert result["ranks"][1] == {"comparable": 1, "different": 0, "uncertain": 1}
    for invalid in (
        blank,
        dict(review, reviewer=" "),
        dict(review, ratings=ratings[:-1]),
        dict(review, ratings=["?"] * 4),
    ):
        with pytest.raises(ValueError):
            score(pairs, invalid)
    with pytest.raises(ValueError):
        score(pairs[::-1], review)


def test_mirrored_rank_keeps_exclusions_and_gates(tmp_path):
    from pid_tune.analysis.before_after import ranked_edges
    from pid_tune.storage.annotations import exclude_pair

    origin = stop(1)

    def negative(i):
        s = stop(i)
        return replace(s, identity=replace(s.identity, direction=-1))

    opposite = negative(2)
    same = stop(3)
    session = {"sha256": "flight", "offset": 0}
    left = Pool(session, (origin,))
    right = Pool(
        session,
        (
            opposite,
            same,
            replace(negative(4), blocked=True),
            replace(negative(5), view=origin.view),
            replace(negative(6), gas_mean=45),
            replace(negative(7), peak=200),
        ),
    )

    def edges(mirror):
        return ranked_edges(
            tmp_path, left, right, "roll", lambda: False, opposite=mirror
        )

    assert edges(False) == [(0, origin.identity, same.identity)]
    assert edges(True) == [(0, origin.identity, opposite.identity)]
    exclude_pair(tmp_path, opposite, origin, True)
    assert not edges(True)


def test_stop_audit_preserves_pairing_and_accounts_for_refusals(tmp_path):
    from pid_tune.analysis.before_after import matched, ranked_edges
    from pid_tune.analysis.stop_audit import StopAudit

    def pool(name, stops):
        return Pool(
            {"sha256": name, "offset": 0, "first_us": 500000},
            tuple(replace(s, source=(name, 0)) for s in stops),
        )

    left = pool(
        "A",
        [
            stop(1),
            stop(2),
            replace(stop(3), blocked=True),
            replace(stop(4), peak=100),
            stop(5),
        ],
    )
    right = pool("B", [stop(6)])
    audit = StopAudit()
    edges = ranked_edges(tmp_path, left, right, "roll", lambda: False, audit=audit)
    assert edges == ranked_edges(tmp_path, left, right, "roll", lambda: False)
    x = {stop(1).identity, stop(2).identity}
    y = {stop(6).identity}
    audit.finish(left, right, "roll", edges, x, y, matched(edges, x, y))
    assert [r.reasons for r in audit.rows] == [
        (),
        ("taken",),
        ("excluded",),
        ("peak",),
        ("window",),
        (),
    ]
    assert audit.rows[0].partner == 5.5 and audit.rows[-1].partner == 0.5
    audit.finish(left, right, "roll", edges, x, set(), {})
    assert audit.rows[0].reasons == ("other_window",)
    right = pool("B", [replace(stop(6), peak=100), replace(stop(7), duration_ms=250)])
    audit = StopAudit()
    edges = ranked_edges(tmp_path, left, right, "roll", lambda: False, audit=audit)
    audit.finish(left, right, "roll", edges, set(), set(), {})
    assert audit.rows[0].reasons == ("mixed",)


def test_gesture_overlay_selection_and_signed_profiles(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from pid_tune.advisor.multivol import Coverage
    from pid_tune.analysis.stop_audit import StopAudit
    from pid_tune.desktop.gesture_overlay import GestureOverlay

    app = widgets.QApplication.instance() or widgets.QApplication([])

    def second(i):
        return replace(stop(i), source=("B", 0))

    a, b = stop(1), second(2)
    c = replace(
        second(3), identity=replace(second(3).identity, direction=-1), gas_mean=55
    )
    d = replace(second(4), inputs=Inputs(missing=("missing_roll",)))
    audit = StopAudit()
    audit.finish(
        Pool({"first_us": 0}, (a,)),
        Pool({"first_us": 0}, (b, c, d)),
        "roll",
        [],
        {},
        {},
        {a.identity: b.identity},
    )
    row = Coverage("roll", 1, "", audit.rows)
    dialog = GestureOverlay(None, row, row.details[0])
    dialog.show()
    app.processEvents()
    assert dialog.choice.currentIndex() == 1 and "Pair selected" in dialog.status.text()
    assert "0.0 °/s" in dialog.values[4].text()
    assert len(dialog.plot.lines) == 2
    assert len(dialog.plot.markers) == 2
    assert "less than 1 ms" in dialog.timing.text()
    assert list(dialog.plot.lines[0].x[[0, -1]]) == [-150, 0]
    dialog.choice.setCurrentIndex(2)
    assert "Manual" in dialog.status.text()
    assert (
        "Opposite direction" in dialog.reason.text()
        and "Throttle deviation" in dialog.reason.text()
    )
    assert "earlier" not in dialog.timing.text()
    assert "less than 1 ms" not in dialog.timing.text()
    assert dialog.plot.markers[1][1] == -250
    assert dialog.plot.lines[1].rows[0][0] == -500
    assert dialog.plot.lines[1].rows[1][0] == 25
    dialog.choice.setCurrentIndex(3)
    assert len(dialog.plot.lines) == 1 and "Incomplete" in dialog.reason.text()
    assert len(dialog.plot.markers) == 1 and "Dash" in dialog.timing.text()
    dialog.choice.setCurrentIndex(0)
    assert all(v.text() == "—" for v in dialog.values)
    dialog.close()
    reverse = GestureOverlay(None, row, row.details[1])
    assert "Pair selected" in reverse.status.text()
    reverse.close()
    solo = GestureOverlay(None, replace(row, details=(row.details[0],)), row.details[0])
    assert not solo.choice.isEnabled() and len(solo.plot.lines) == 1
    solo.close()


def test_release_crossings_interpolation_and_incomplete_windows():
    from pid_tune.analysis.release import Release, release

    a = stop(1)

    def measured(primary):
        return release(replace(a, inputs=Inputs((tuple(primary),))))

    assert release(a).half_ms == pytest.approx(-75)
    assert release(a).duration_ms == pytest.approx(90)
    assert release(replace(a, identity=replace(a.identity, direction=-1))) == release(a)
    assert measured([500] * 100 + [0] * 51).half_ms == pytest.approx(-50.5)
    assert measured([500] * 100 + [0] * 51).duration_ms == pytest.approx(0.6)
    assert measured([500] * 100 + [250] * 30 + [0] * 21).half_ms == pytest.approx(-50)
    assert measured([500] * 100 + [200, 300] + [0] * 49) == Release()
    assert measured([500] * 100 + [200] * 51).duration_ms is None
    assert measured([500] * 100 + [200] * 51).half_ms is not None
    assert measured([500] * 150 + [np.nan]) == Release()
    assert measured([500] * 151) == Release()
    assert release(replace(a, inputs=Inputs())) == Release()

import numpy as np
import pytest

from pid_tune.analysis.events import detect


def find(t, x, gas=None, gyro=None, ranges=None):
    return detect(
        t,
        {"roll": x},
        {"roll": gyro} if gyro is not None else {},
        gas,
        ranges if ranges is not None else [(0, len(t))],
    ).events


@pytest.mark.parametrize("rate", [1000, 2000, 4000, 8000])
def test_stop_thresholds_and_hold(rate):
    t = np.arange(0, 600000, 1000000 // rate)

    def events(peak, hold):
        x = np.where(t < 200000, peak, np.where(t < 200000 + hold, 40, 45))
        return find(t, x)

    assert not events(149, 60000)
    assert not events(150, 59000)
    (stop,) = events(150, 60000)
    assert stop.kind == "stop" and stop.at_us == 200000
    assert stop.duration_ms == 150 and stop.plateau
    assert stop.gas is None
    t0 = stop.anchor
    x = np.where(t < 200000, -150, 0)
    assert not find(t, x, ranges=[(0, t0), (t0, len(t))])
    assert not find(t, x, ranges=[(0, t0 + 3), (t0 + 3, len(t))])
    assert find(t, x)[0].direction == -1


@pytest.mark.parametrize("rate", [1000, 2000, 4000, 8000])
def test_inversion_and_gyro_independence(rate):
    t = np.arange(0, 600000, 1000000 // rate)
    x = np.where(t < 200000, 150, np.where(t < 259000, 0, -150))
    gyro = np.where(t < 209000, 150, -150)
    (e,) = find(t, x, gyro=gyro)
    assert e.kind == "reverse" and e.at_us == 200000 and e.gyro_delay_ms == 9
    assert e.amplitude == e.opposite == 150
    (mirror,) = find(t, -x)
    assert mirror.direction == -1 and mirror.anchor == e.anchor
    assert mirror.gyro_delay_ms is None
    x[(t >= 259000) & (t < 260000)] = 0
    (stop,) = find(t, x)
    assert stop.kind == "stop"


def test_oscillation_and_exact_reversal_window():
    t = np.arange(500) * 1000
    x = np.full(len(t), 90.0)
    x[100] = 150
    x[180:200] = -30
    x[300] = -150
    (e,) = find(t, x)
    assert e.kind == "reverse" and e.anchor == 180
    x[300:302] = [90, -150]
    assert not find(t, x)


def test_gas_boundaries_recovery_and_grouping():
    t = np.arange(700) * 1000
    x = np.where(t < 300000, -200, 0)
    g = np.interp(t, [0, 300000, 400000, 600000], [5, 5, 45, 45])
    result = detect(t, {"roll": x, "pitch": -x}, {}, g, [(0, len(t))])
    a, b, c = result.events
    assert a.passage == b.passage != c.passage
    assert a.gas.state == "low" and a.gas.recovery and a.gas.before == 5
    assert c.kind == "throttle" and c.at_us == 350000 and c.amplitude == 40
    assert c.duration_ms == 100
    (down,) = find(t, x * 0, 100 - g)
    assert down.direction == -1 and down.amplitude == 40
    assert not find(t, x * 0, np.linspace(10, 29.99, len(t)))
    assert find(t, x, np.full(len(t), 5.1))[0].gas.state == "held"


def test_interrupted_unknown_and_aborted():
    t = np.arange(500) * 1000
    x = np.where(t < 200000, 200.0, 0.0)
    x[210] = np.nan
    assert not find(t, x)
    assert detect(t, {}, {}, None, [(0, 500)]).status == "missing"
    assert detect(t, {"roll": x}, {}, None, []).status == "excluded"
    assert detect(t, {"roll": x}, {}, None, [(0, 500)]).status == "empty"
    with pytest.raises(InterruptedError):
        detect(t, {"roll": x}, {}, None, [(0, 500)], lambda: True)


def test_arrow_block_boundaries_are_not_breaks(tmp_path):
    import pyarrow as pa

    from pid_tune.analysis.events import analyze_session

    time = np.arange(700) * 1000
    table = pa.table(
        {"time": time, "setpoint[0]": np.where(time < 300000, -180.0, 0.0)}
    )
    session = {
        "arrow": "flight.arrow",
        "frames": 700,
        "fields": {"setpoint[0]": {"unit": "deg/s"}},
        "capabilities": {
            "clock_valid": True,
            "mixer_throttle": False,
            "conversions": {},
        },
        "interruptions": [],
        "free_flight_ranges": [(0, 700)],
    }
    results = []
    for n in (17, 300, 700):
        with pa.ipc.new_file(str(tmp_path / session["arrow"]), table.schema) as writer:
            writer.write_table(table, max_chunksize=n)
        results.append(analyze_session(tmp_path, session))
    assert results[0] == results[1] == results[2]
    assert results[0].events[0].anchor == 300
    session["free_flight_ranges"] = [(0, 300), (300, 700)]
    assert not analyze_session(tmp_path, session).events

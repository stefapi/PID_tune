from dataclasses import replace

import numpy as np
import pyarrow as pa
import pytest

from pid_tune.analysis.multiflight import Selection, common_response, compare, delta


def flight(cache, i, rate=2000, gas=25, cut=None):
    n = rate * 30
    time = np.arange(n) * (1000000 // rate) + 10000000 * i
    t = np.arange(rate // 10) / rate
    impulse = np.exp(-90 * t) * np.sin(200 * t)
    impulse = np.r_[np.zeros(round(0.003 * rate)), impulse / impulse.sum()]
    x = np.random.default_rng(42).standard_normal(n)
    y = np.convolve(x, impulse)[:n]
    table = pa.table(
        {
            "time": time,
            "setpoint[0]": x,
            "gyroADC[0]": y,
            "setpoint[3]": np.broadcast_to(gas, n),
        }
    )
    path = cache / f"{i}.arrow"
    with pa.ipc.new_file(str(path), table.schema) as writer:
        writer.write_table(table)
    s = {
        "file": f"{i}.bbl",
        "index": 1,
        "sha256": str(i) * 64,
        "offset": 0,
        "arrow": path.name,
        "frames": n,
        "measured_hz": rate,
        "free_flight_ranges": [[0, n]],
        "interruptions": [] if cut is None else [{"frame": cut}],
        "capabilities": {
            "clock_valid": True,
            "mixer_throttle": True,
            "conversions": {},
        },
        "fields": {
            k: {"unit": "%" if k == "setpoint[3]" else "deg/s"}
            for k in table.column_names
        },
        "first_us": int(time[0]),
        "last_us": int(time[-1]),
    }
    return Selection(s, 0, int(time[-1] - time[0]) + 1)


def test_four_native_clocks_and_common_band(tmp_path):
    selections = [
        flight(tmp_path, i, r) for i, r in enumerate((1000, 2000, 4000, 2000))
    ]
    selections[1] = replace(selections[1], start_us=2000000)
    result = compare(tmp_path, selections, 0, 20, 900)
    assert result.edges[-1] == 500
    assert result.gas == (2,)
    assert result.transfer.shape[0] == 4 and np.isfinite(result.transfer).all()
    for r in result.results:
        assert r.response.step and r.response.step.rise_ms == pytest.approx(
            6.74, abs=0.4
        )
        assert r.band_rms**2 == pytest.approx(r.density @ np.diff(result.edges))
    assert result.results[1].metrics.duration_us < result.results[0].metrics.duration_us
    a, b = result.results[:2]
    with pytest.raises(ValueError, match="Incompatible"):
        common_response([a, replace(b, response=replace(b.response, method="other"))])
    assert delta(0, 3) == (3, None)
    assert delta(None, 2) == (None, None)
    assert delta(-10, -8, False) == (2, None)


def test_common_gas_cuts_and_refusals(tmp_path):
    a = flight(tmp_path, 0, gas=np.repeat([25, 85], 30000), cut=15000)
    b = flight(tmp_path, 1)
    result = compare(tmp_path, [a, b], 0)
    assert result.gas == (2,)
    x = result.results[0]
    assert x.metrics.runs == 2 and x.excluded and x.metrics.duration_us < 15000000
    s = x.response.spectrum
    assert not np.any((s.starts < 15000) & (s.starts + s.size > 15000))
    with pytest.raises(ValueError, match="throttle class"):
        compare(tmp_path, [a, flight(tmp_path, 2, gas=65)], 0)
    with pytest.raises(ValueError, match="Nyquist"):
        compare(tmp_path, [a, b], 0, 1100, 1200)
    with pytest.raises(ValueError, match="separate"):
        compare(tmp_path, [a, a], 0)
    with pytest.raises(ValueError, match="window"):
        compare(tmp_path, [replace(a, stop_us=5000), b], 0)
    with pytest.raises(InterruptedError):
        compare(tmp_path, [a, b], 0, cancelled=lambda: True)
    b.session["fields"]["gyroADC[0]"]["unit"] = "raw"
    with pytest.raises(ValueError, match="unit"):
        compare(tmp_path, [a, b], 0)


def test_multiflight_dialog(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from pid_tune.desktop.multiflight import MultiDialog
    from pid_tune.storage.profiles import live_flights

    app = widgets.QApplication.instance() or widgets.QApplication([])
    flights = live_flights(tmp_path, [flight(tmp_path, i).session for i in range(5)])
    d = MultiDialog(None, tmp_path, flights, 1)
    d.show()
    d.checks[2].click()
    d.checks[3].click()
    assert not d.checks[4].isEnabled()
    d.ranges[3][0].setValue(1.25)
    d.run.click()
    assert d.worker.wait(10000)
    app.processEvents()
    assert d.result and len(d.psd.lines) == len(d.step.lines) == len(d.peaks.lines) == 4
    before = d.result
    revised = [replace(f, correction=14, revision=1, uid="one") for f in flights]
    d.refresh_profiles(revised)
    assert d.result is before and d.flights[0].correction == 14
    assert "Same profile confirmed" in d.warning.text()
    colors = d.palette.copy()
    d.reference.setCurrentIndex(3)
    assert d.result is before and d.palette == colors
    assert d.grid.horizontalHeaderItem(4).text() == "Flight 4 · A"
    d.tabs.setCurrentIndex(1)
    d.common.click()
    assert len(d.transfer.lines) == 4 and not d.grab().isNull()
    d.checks[3].click()
    assert d.result is None and d.reference.currentData() == 0
    d.checks[3].click()
    assert d.ranges[3][0].value() == 1.25 and d.palette == colors
    d.close()

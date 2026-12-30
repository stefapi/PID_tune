from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from pid_tune.analysis import filtering, noise
from pid_tune.analysis.diagnostics import (
    background,
    filter_cards,
    temporal,
    throttle,
    transverse,
)
from pid_tune.analysis.events import Event, Gas
from pid_tune.analysis.stop_response import BandChange, measure

STOP = Event(
    "stop",
    "roll",
    0,
    200,
    240,
    200000,
    1,
    300,
    150,
    (0, 510),
    Gas(0, 10, "low", False),
    False,
)


def test_command_boundary_and_deduplication():
    t = np.arange(510) * 1000
    cmd = np.where(t >= 270000, -100.0, 0.0)

    def case(at):
        y = np.where((t >= at) & (t < at + 15000), -80.0, 0.0)
        return replace(STOP, response=measure(t, cmd, y, {}, 200, 1))

    cards, counts = temporal([case(230000), case(270000)], "roll")
    assert counts == {"control": 2, "authority": 0}
    (c,) = cards
    assert c.count == 1 and c.eligible == 2 and c.limited
    assert "Rebound" in c.proofs[0].detail
    r = measure(
        t,
        t * 0.0,
        80 * np.sign(np.sin(t * 0.0002)),
        {"motorPercent[0]": t * 0.0},
        200,
        1,
    )
    cards, _ = temporal([replace(STOP, response=r)], "roll")
    assert {c.family for c in cards} == {"authority", "control"}
    assert all(c.count == 1 for c in cards)
    assert "alternations" in cards[0].proofs[0].detail


def test_transverse_requires_quiet_command():
    t = np.arange(510) * 1000
    v = {"gyroADC[0]": t * 0 + 200, "gyroADC[1]": t * 0 + 50, "setpoint[1]": t * 0}
    data = SimpleNamespace(
        time=t, channels={key: SimpleNamespace(unit="deg/s") for key in v}, values=v
    )
    assert transverse(data, STOP)
    v["setpoint[1]"][150] = 80
    assert not transverse(data, STOP)


def test_context_and_pilot_activity():
    time = np.arange(3000) * 1000
    gyro = 2 * np.sin(2 * np.pi * 40 * time / 1e6)

    def baseline(items):
        return background(
            time,
            gyro,
            time * 0.0,
            time * 0.0 + 20,
            [(0, len(time))],
            1000,
            items,
            lambda: False,
        )

    value = baseline([])
    assert value == pytest.approx(2, abs=0.01)

    def change(cmd):
        return replace(
            STOP,
            kind="throttle",
            axis="gas",
            view=(0, 2000),
            bands=(BandChange("roll", "", (2, 40), (1, cmd)),),
        )

    pair = [change(1), change(11)]
    assert baseline(pair) is None
    cards, total = throttle(pair, "roll", value)
    assert total == 2 and cards[0].count == 1 and cards[0].limited
    assert throttle(pair, "roll", None) == ([], 0)
    assert throttle(pair, "roll", 11) == ([], 2)


def test_filter_requires_coherent_excited_bins():
    rng = np.random.default_rng(42)
    t = np.arange(8000) * 1000
    x = rng.normal(size=len(t))
    n = noise.spectra(t, x, 1000, [(0, len(t))])

    def analyze(y):
        spec = SimpleNamespace(windows=n, pair=filtering.compare(n, x, y))
        return filter_cards("roll", spec)[0]

    assert not analyze(rng.normal(size=len(t)))
    assert not analyze(0.1 * x)
    assert {c.rule for c in analyze(np.roll(x, 8))} == {"delay", "attenuation"}

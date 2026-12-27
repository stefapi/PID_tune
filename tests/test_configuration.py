import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from pid_tune.analysis.configuration import compare, fingerprints
from pid_tune.blackbox.headers import parameters, sessions
from pid_tune.blackbox.settings import resolve
from pid_tune.storage import profiles


def flight(family="2025.12.x", **headers):
    log = {"family": family, "parameters": resolve(headers, family)}
    return profiles.Flight(("abc", 0), log, None, None, None, 0)


def rows(a, b):
    return {r.key: r for r in compare(a, b)}


def test_cross_family_is_explicit_and_symmetric():
    old = flight(
        "3.1.x",
        gyro_lowpass_hz="100",
        dynThrPID="10",
        gyro_soft_type="0",
        rollPID="30,40,50",
        rcRate="100",
    )
    new = flight(
        gyro_lpf1_static_hz="120",
        tpa_rate="0",
        gyro_lpf1_type="0",
        rollPID="30,40,50",
        rc_rates="100,100,100",
    )
    d = rows(old, new)
    assert d["gyro_lpf1_static_hz"].a.source == "gyro_lowpass_hz"
    assert d["gyro_lpf1_static_hz"].delta == 20
    assert d["tpa_rate"].delta == -10 and d["tpa_rate"].relative is None
    assert d["rollPID.P"].status == d["gyro_lpf1_type"].status == "family"
    assert d["rcRate"].status == d["rc_rates.yaw"].status == "unsupported"
    back = rows(new, old)
    assert set(d) == set(back)
    for k, r in d.items():
        assert r.status == back[k].status
        if r.delta is not None:
            assert r.delta == -back[k].delta


def test_states_reference_and_models():
    a = flight(
        rollPID="0,40,10", gyro_lpf2_static_hz="0", rates_type="0", rates="70,70,70"
    )
    b = flight(rollPID="10,60,8", rates_type="3", rates="70,70,70", debug_mode="0")
    d = rows(a, b)
    assert d["rollPID.P"].delta == 10 and d["rollPID.P"].relative is None
    assert d["rollPID.I"].relative == 50
    assert d["rates.roll"].status == "rates_type"
    assert d["rates_type"].delta is None
    assert d["debug_mode"].b.state == "disabled"
    assert d["gyro_lpf2_static_hz"].a.state == "disabled"
    assert d["gyro_lpf2_static_hz"].status == "missing"
    assert (
        rows(a, flight(gyro_lpf2_static_hz="120"))["gyro_lpf2_static_hz"].delta is None
    )
    assert rows(a, flight(rollPID="1,2"))["rollPID.D"].status == "invalid"
    assert fingerprints(d.values()) == fingerprints(compare(b, a))[::-1]


@pytest.mark.parametrize(
    ("field", "value", "status"),
    [
        ("unit", "Hz", "unit"),
        ("source", "gyro_lowpass_hz", "source"),
        ("value", False, "invalid"),
    ],
)
def test_bad_provenance(field, value, status):
    a = flight(tpa_rate="0")
    b = flight(tpa_rate="0")
    b.log["parameters"]["tpa_rate"][field] = value
    r = rows(a, b)["tpa_rate"]
    assert r.status == status and r.delta is None
    assert fingerprints(compare(a, b)) == (None, None)


def test_alias_conflict_and_unknown():
    a = flight("3.1.x", tpa_rate="40", dynThrPID="10")
    b = flight(tpa_rate="10")
    r = rows(a, b)["tpa_rate"]
    assert r.status == "ambiguous" and "dynThrPID" in r.a.raw and r.delta is None
    assert rows(flight("unknown", tpa_rate="50"), b)["tpa_rate"].status == "unsupported"


def test_v1_migration_keeps_confirmed_values(tmp_path):
    s = {
        "sha256": "abc",
        "offset": 0,
        "file": "flight.bbl",
        "parameters": resolve({"motor_poles": "12"}, "2025.12.x"),
        "frames": 500,
    }
    profiles.register(tmp_path, [s])
    _, (original,) = profiles.library(tmp_path)
    p = profiles.save(tmp_path, profiles.Hardware("AOS", poles=14))
    profiles.associate(tmp_path, original, p)
    with closing(sqlite3.connect(tmp_path / "profiles.sqlite")) as db, db:
        db.execute("pragma user_version=1")
    with closing(sqlite3.connect(tmp_path / "index.sqlite")) as db, db:
        db.execute(
            "CREATE TABLE sessions(source_sha256 TEXT,offset INTEGER,report TEXT)"
        )
        db.execute(
            "INSERT INTO sessions VALUES('abc',0,?)",
            (
                json.dumps(
                    dict(
                        s,
                        measured_hz=1999.5,
                        family="2025.12.x",
                        file=None,
                        flight_segments=[{"armed": True, "mode": "acro"}],
                    )
                ),
            ),
        )
    _, (current,) = profiles.library(tmp_path)
    assert (
        current.uid == p.uid
        and current.snapshot == p.hardware
        and current.log["file"] == "flight.bbl"
    )
    assert current.log["measured_hz"] == 1999.5 and current.log["modes"] == ["acro"]
    d = rows(current, replace(current, correction=18))
    assert (
        d["rpm.poles"].delta == 6
        and d["hardware.poles"].delta == d["motor_poles"].delta == 0
    )


def test_aos_headers():
    root = Path(__file__).resolve().parents[1] / "data/blackbox/chirp"

    def read(name):
        s = next(sessions(root / name))
        return replace(flight(), log={"family": s.family, "parameters": parameters(s)})

    a, b, c = map(
        read,
        (
            "20250907_aosmini_00.bbl",
            "20250918_aosmini_00.bbl",
            "20250918_aosmini_01.bbl",
        ),
    )
    left, right = fingerprints(compare(a, b))
    assert left == right and left
    live = {r.key: r.delta for r in compare(a, b) if r.status == "changed"}
    assert live == {
        "rc_smoothing_active_cutoffs_ff_sp_thr.setpoint": -1,
        "rc_smoothing_active_cutoffs_ff_sp_thr.throttle": -1,
    }
    changes = {
        r.key: r.delta
        for r in compare(a, c)
        if r.status == "changed" and r.group != "session"
    }
    assert changes == {
        "rollPID.P": -7,
        "rollPID.I": -10,
        "rollPID.D": -18,
        "pitchPID.P": -12,
        "pitchPID.I": -20,
        "pitchPID.D": -31,
    }

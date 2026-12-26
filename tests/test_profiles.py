import json
import sqlite3
from contextlib import closing

import pytest

from pid_tune.storage import annotations, profiles
from pid_tune.storage.profiles import Hardware


def session(offset=0, poles=12):
    return {
        "sha256": "a" * 64,
        "offset": offset,
        "frames": 500,
        "craft": "AOS",
        "board": "FC",
        "file": "test.bbl",
        "index": offset + 1,
        "firmware": "Betaflight 2025.12",
        "start_datetime": "2025-09-10",
        "parameters": {
            "motor_poles": {"value": poles, "raw": str(poles), "unit": "poles"}
        },
    }


@pytest.mark.parametrize(
    "values",
    [
        {"name": " "},
        {"poles": 0},
        {"poles": 13},
        {"poles": 256},
        {"mass_g": -1},
        {"kv_rpm_per_v": float("inf")},
        {"size_in": 0},
    ],
)
def test_invalid_hardware(values):
    with pytest.raises(ValueError):
        Hardware(**{"name": "AOS", **values})


def test_migration_and_reimport(tmp_path):
    s = session()
    with closing(sqlite3.connect(tmp_path / "index.sqlite")) as db, db:
        db.execute(
            "CREATE TABLE sessions(source_sha256 TEXT, offset INTEGER,report TEXT)"
        )
        for report in ("invalid", json.dumps(session(poles=14)), json.dumps(s)):
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (s["sha256"], 0, report))
    _, (flight,) = profiles.library(tmp_path)
    assert flight.poles == (12, "journal")
    profiles.correct(tmp_path, flight, 16)
    profiles.register(tmp_path, [dict(s, file="renamed.bbl")])
    _, (updated,) = profiles.library(tmp_path)
    assert updated.log["file"] == "renamed.bbl"
    assert updated.recorded == 12 and profiles.session_poles(tmp_path, s) == (
        16,
        "correction",
    )
    with pytest.raises(ValueError):
        profiles.correct(tmp_path, flight, None)
    with closing(sqlite3.connect(tmp_path / "profiles.sqlite")) as db:
        assert db.execute("pragma user_version").fetchone() == (profiles.VERSION,)
        db.execute("pragma user_version=9")
    with pytest.raises(ValueError, match="incompatible"):
        profiles.library(tmp_path)


def test_confirmed_hardware_is_session_specific(tmp_path):
    s = session()
    t = session(1, None)
    profiles.register(tmp_path, [s, t])
    a, b = [
        profiles.save(tmp_path, Hardware("AOS", board="fc", poles=n)) for n in (14, 16)
    ]
    _, (second, first) = profiles.library(tmp_path)
    assert (
        a.uid != b.uid and first.suggests(a) and first.suggests(b) and first.uid is None
    )
    profiles.associate(tmp_path, first, a)
    profiles.associate(tmp_path, second, b)
    key = annotations.Identity("v", "stop", "roll", 100, 5, 1)
    annotations.save(tmp_path, s, key, 0, annotations.Review(note="à revoir"))
    profiles.save(tmp_path, Hardware("Nouveau", poles=18), previous=b)
    archived = profiles.save(tmp_path, a.hardware, previous=a, archived=True)
    _, (second, first) = profiles.library(tmp_path)
    assert (first.uid, second.uid) == (a.uid, b.uid)
    assert first.snapshot.poles == 14 and first.poles == (12, "journal")
    assert profiles.session_poles(tmp_path, t) == (16, "profil confirmé")
    assert not first.suggests(archived)
    with pytest.raises(ValueError):
        profiles.associate(tmp_path, second, a)
    with pytest.raises(ValueError):
        profiles.save(tmp_path, a.hardware, previous=a)
    profiles.save(tmp_path, archived.hardware, previous=archived)
    profiles.associate(tmp_path, first, None)
    _, (second, first) = profiles.library(tmp_path)
    assert first.uid is None and second.uid == b.uid
    assert annotations.history(tmp_path, s)[key][0].note == "à revoir"
    with profiles.database(tmp_path) as db:
        assert db.execute("SELECT COUNT(*) FROM changes").fetchone() == (3,)


def test_local_mechanical_conversion_preserves_import_and_snapshot(tmp_path):
    from copy import deepcopy

    from pid_tune.analysis.explorer import catalogue

    s = session(poles=None) | {
        "family": "2025.12.x",
        "fields": {"eRPM[0]": {"unit": "raw_eRPM"}},
        "capabilities": {
            "conversions": {},
            "unavailable_conversions": {"motorHz[0]": "motor_poles:missing"},
        },
    }
    raw = deepcopy(s)
    profiles.register(tmp_path, [s])
    profile = profiles.save(tmp_path, Hardware("AOS", poles=12))

    def current():
        return profiles.live_flights(tmp_path, [s])[0]

    profiles.associate(tmp_path, current(), profile)
    before = profiles.rpm_view(tmp_path, s)
    profiles.save(tmp_path, Hardware("AOS", poles=16), previous=profile)
    assert profiles.rpm_view(tmp_path, s) == before
    assert before["rpm_origin"] == "profil confirmé"
    assert catalogue(before)["motorHz[0]"].factor == pytest.approx(100 / 360)
    profiles.correct(tmp_path, current(), 14)
    after = profiles.rpm_view(tmp_path, s)
    assert catalogue(after)["motorHz[0]"].factor == pytest.approx(100 / 420)
    assert "motorHz[0]" not in catalogue(
        profiles.rpm_view(tmp_path, s | {"family": "unknown"})
    )
    assert profiles.rpm_view(tmp_path, s | {"offset": 1}) == s | {"offset": 1}
    profiles.correct(tmp_path, current(), None)
    assert profiles.rpm_view(tmp_path, s) == before and s == raw

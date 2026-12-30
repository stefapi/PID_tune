"""Contract of the descriptive sweep comparator and independent AE reference."""

import csv
import os
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from pid_tune.analysis.sweeps import (
    Sample,
    blockers,
    changes,
    collect,
    compare,
    presets,
    windows,
)
from pid_tune.importer import Library
from pid_tune.storage.profiles import live_flights

ROOT = Path(__file__).resolve().parents[1]


def sample(i, cells):
    return Sample(
        {"sha256": str(i), "offset": 0, "firmware": "same", "parameters": {}},
        None,
        "acro",
        2000,
        {"roll": cells},
    )


def test_weight_per_class_missing_d_and_incompatible_groups():
    a, b, c = (1, 0, 2), (2, 0, 2), (3, 0, 2)
    x = sample(1, {a: [(2, 7)] * 20, b: [(8, 3)], c: [(100, 80)]})
    y = sample(2, {a: [(4, 1)], b: [(2, None)]})
    assert compare([x, y], "roll") == ([a, b], [([20, 1], 5, 5), ([1, 1], 3, None)])
    assert compare([x, x], "roll") == ([], [])
    assert compare([x, sample(3, {})], "roll")[0] == []
    for reason, other in (
        ("mode", replace(y, mode="angle")),
        ("battery", replace(y, battery=1300)),
        ("hardware", replace(y, session=y.session | {"board": "other"})),
    ):
        assert reason in blockers([x, other])
        assert compare([x, other], "roll") == ([], [])
    assert "profile" in blockers([replace(x, uid="A"), replace(y, uid="B")])


@pytest.mark.parametrize("rate", [1000, 2000])
def test_windows_respect_support_and_time(rate):
    n = rate // 4
    x = np.arange(n) * 1000 / rate
    v = {"setpoint[0]": x, "gyroADC[0]": x * 0.9, "setpoint[3]": np.full(n, 23)}
    result = windows(v, 0, [(0, n)], rate)
    assert list(result) == [(2, 1, 2)]
    assert result[(2, 1, 2)] == [(pytest.approx(10), None)]
    assert not windows(v, 0, [(0, n - 1), (n - 1, n)], rate)
    v["gyroADC[0]"][0] = np.nan
    assert not windows(v, 0, [(0, n)], rate)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="Real flights")
def test_audit_sweeps(tmp_path):
    with closing(Library(tmp_path)) as library:
        sessions = []
        for path in sorted((ROOT / "data/blackbox").glob("*.bbl")):
            entry = library.import_file(path)
            sessions.extend(
                s | {"file": path.name, "sha256": entry["sha256"]}
                for s in entry["sessions"]
            )
        flights = live_flights(library.cache.path, sessions)
        data = collect(library.cache.path, flights + flights)
    assert len(data) == 21
    with (ROOT / "doc/audit-bbl-ae/mesures.csv").open(encoding="utf-8-sig") as file:
        expected = {
            (r["file"], int(r["session"])): r
            for r in csv.DictReader(file, delimiter=";")
            if r["cells"]
        }
    for s in data:
        s.session["original"] = s.session["file"]
        s.session["file"] = "renamed.bbl"
    groups = presets(data)
    assert [(k, len(g)) for k, g in groups] == [
        ("FF", 3),
        ("I", 4),
        ("D", 6),
        ("Master", 5),
    ]
    for control, group in groups:
        changed, other = changes(group)
        assert len(other) == 1
        assert {k for a, k in changed} == (
            {"P", "I", "D"} if control == "Master" else {control}
        )
        common, rows = compare(group, "roll")
        for s, (counts, error, d) in zip(group, rows, strict=True):
            r = expected.pop((s.session["original"], s.session["index"]))
            assert len(common) == int(r["cells"])
            assert sum(counts) == int(r["windows"])
            assert round(error, 2) == float(r["matched_R_rel"])
            assert round(d, 2) == float(r["matched_R_D"])
    assert not expected
    assert blockers(
        [s for s in data if s.session["original"] in ("4s.bbl", "pd_06.bbl")]
    ) == ["battery"]

from copy import deepcopy
from dataclasses import replace

import pytest

from pid_tune.analysis.review import Mark, compare, read, template
from pid_tune.storage.annotations import Identity, Review, history, save, unmatched


def test_rename_isolation_conflict_restore_and_migration(tmp_path):
    s = {"sha256": "abc", "offset": 42, "file": "original"}
    k = Identity("v1", "stop", "roll", 50000, 41, -1)
    save(tmp_path, s, k, 0, Review("confirmed", note="Reference"))
    save(tmp_path, s, k, 1, Review("excluded", note="À écarter"))
    with pytest.raises(ValueError, match="elsewhere"):
        save(tmp_path, s, k, 1, Review())
    assert not history(tmp_path, dict(s, offset=0))
    assert not history(tmp_path, dict(s, sha256="def"))
    s["file"] = "renamed"
    versions = history(tmp_path, s)[k]
    assert versions[0].date and versions[0].blocked
    save(tmp_path, s, k, 2, versions[1])
    restored = history(tmp_path, s)[k][0]
    assert (
        restored.revision == 3 and restored.note == "Reference" and not restored.blocked
    )
    current = replace(k, method="v2")
    assert unmatched(history(tmp_path, s), {current}) == {k: restored}
    save(tmp_path, s, current, 0, replace(restored, source=k))
    assert not unmatched(history(tmp_path, s), {current})
    save(tmp_path, s, current, 1, Review())
    assert unmatched(history(tmp_path, s), {current}) == {k: restored}
    with pytest.raises(ValueError):
        save(tmp_path, s, current, 2, Review("wrong"))
    save(tmp_path, s, current, 2, Review("wrong", "Inversion"))
    assert history(tmp_path, s)[current][0].blocked


def test_require_complete_negative_intervals_and_source():
    time = [0, 100, 200, 300, 400]
    blank = template("abc", {"offset": 1, "free_flight_ranges": [(0, 2), (3, 5)]}, time)
    sheet = deepcopy(blank)
    sheet["reviewer"] = "A"
    a, b = sheet["sections"]
    a["reviewed"] = True
    with pytest.raises(ValueError):
        read(sheet, blank, time)
    b["reviewed"] = True
    assert read(sheet, blank, time) == []
    event = {
        "kind": "stop",
        "axis": "roll",
        "direction": 1,
        "regime": "low",
        "frame": 1,
    }
    a["events"].append(event)
    assert read(sheet, blank, time)[0].at_us == 100
    for invalid in [
        dict(sheet, offset=0),
        dict(sheet, sections=[a]),
        dict(sheet, sha256="xyz"),
    ]:
        with pytest.raises(ValueError):
            read(invalid, blank, time)
    a["events"].append(event)
    with pytest.raises(ValueError):
        read(sheet, blank, time)
    a["events"].pop()
    event["frame"] = 2
    with pytest.raises(ValueError):
        read(sheet, blank, time)


def test_one_to_one_direction_segment_and_negative_windows():
    a = Mark(0, "stop", "roll", "held", 1, 1000, 1)
    b = replace(a, at_us=1100, frame=2)
    c = replace(a, at_us=5000, frame=3, segment=1)
    r = compare([a, c], [a, b, replace(c, direction=-1), replace(c, segment=0)], 200)
    assert r["total"] == {"matched": 1, "only_a": 1, "only_b": 3}
    assert len(r["differences"]) == 4
    assert compare([a], [b], 99)["total"]["matched"] == 0
    r = compare([a], [a, b], 100, True)
    assert r["total"]["precision"]["value"] == 0.5
    assert r["total"]["recall"]["value"] == 1
    assert r["differences"][0]["status"] == "false_positive"
    assert compare([], [], 0, True)["total"]["precision"] is None
    with pytest.raises(ValueError):
        compare([], [], -1)

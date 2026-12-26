"""T01 batch import, interruption and recovery of local derived data."""

import json
import sqlite3
import sys
from contextlib import closing

import pytest

from pid_tune import cli, importer
from pid_tune.blackbox.headers import SIGNATURE
from pid_tune.storage import cache

HEADER = (
    SIGNATURE
    + b"""
H Data version:2
H Firmware revision:Betaflight 2025.12.0
H blackbox_high_resolution:0
H I interval:1
H P interval:1
H Field I name:loopIteration,time,gyroADC[0],setpoint[0]
H Field I signed:0,0,1,1
H Field I predictor:0,0,0,0
H Field I encoding:1,1,0,0
"""
)
END = b"E\xffEnd of log\x00"
FIRST = b"I\x00\x64\x03\x06"
SHORT = HEADER + FIRST + END
LONG = HEADER + FIRST + b"I\x01\x70\x02\x01" + END


def test_heterogeneous_batch(tmp_path, monkeypatch, capsys):
    a = tmp_path / "flight.BbL"
    b = tmp_path / "copy.bFl"
    c = tmp_path / "other" / a.name
    c.parent.mkdir()
    originals = {a: LONG + SHORT, b: LONG + SHORT, c: SHORT}
    for path, data in originals.items():
        path.write_bytes(data)
    paths = [a, b, tmp_path / "unreadable.bbl", c]
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "pid-tune",
            "--cache",
            str(tmp_path / "cache"),
            "--progress",
            *map(str, paths),
        ],
    )
    assert cli.main() == 1
    output = capsys.readouterr()
    report = json.loads(output.out)
    assert report["status"] == "error"
    first, duplicate, missing, last = report["files"]
    assert duplicate["duplicate_of"] == first["index"] == 1
    assert duplicate["sha256"] == first["sha256"] != last["sha256"]
    assert first["file"] == last["file"] and last["index"] == 4
    assert missing["error"] and missing["status"] == "error"
    assert [s["frames"] for s in first["sessions"]] == [2, 1]
    assert first["sessions"][1]["offset"] == len(LONG)
    assert last["sessions"][0]["frames"] == 1
    events = [json.loads(line) for line in output.err.splitlines()]
    assert [
        e["status"] for e in events if e["index"] == 1 and e.get("session") == 2
    ] == ["pending", "reading", "analyzing", "partial"]
    assert all(path.read_bytes() == data for path, data in originals.items())


def test_cli_cancel_and_resume(tmp_path, monkeypatch, capsys):
    src = tmp_path / "multi.bbl"
    src.write_bytes(LONG + SHORT + LONG)
    folder = tmp_path / "cache"
    monkeypatch.setattr(
        sys, "argv", ["pid-tune", "--cache", str(folder), str(src), str(src)]
    )
    original = importer.summarize

    def interrupt(*args):
        if args[2].offset == len(LONG):
            raise KeyboardInterrupt
        return original(*args)

    monkeypatch.setattr(importer, "summarize", interrupt)
    assert cli.main() == 130
    report = json.loads(capsys.readouterr().out)
    first, second = report["files"]
    assert report["status"] == first["status"] == "cancelled"
    assert second["status"] == "pending"
    assert [s["status"] for s in first["sessions"]] == [
        "partial",
        "cancelled",
        "pending",
    ]
    assert len(list(folder.glob("*.arrow"))) == 1
    assert not any(p.is_dir() for p in folder.iterdir())
    monkeypatch.setattr(importer, "summarize", original)
    assert cli.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "completed"
    assert [s["cached"] for s in report["files"][0]["sessions"]] == [True, False, False]
    assert report["files"][1]["duplicate_of"] == 1


@pytest.mark.parametrize(
    "damage", ["delete", "truncate", "replace", "report", "checks"]
)
def test_cache_rebuilds_only_invalid_session(tmp_path, damage):
    src = tmp_path / "multi.bbl"
    src.write_bytes(LONG + SHORT)
    folder = tmp_path / "cache"
    with closing(importer.Library(folder)) as lib:
        first, last = lib.import_file(src)["sessions"]
        arrow = folder / last["arrow"]
        original = arrow.read_bytes()
        if damage == "delete":
            arrow.unlink()
        elif damage == "truncate":
            arrow.write_bytes(original[:18])
        elif damage == "replace":
            replacement = tmp_path / "different.arrow"
            replacement.write_bytes(bytes(len(original)))
            replacement.replace(arrow)
        else:
            with lib.cache.db as db:
                sql = (
                    "UPDATE sessions SET report='{' WHERE cache_key=?"
                    if damage == "report"
                    else "DELETE FROM session_checks WHERE cache_key=?"
                )
                db.execute(sql, (arrow.stem,))
        previous, repaired = lib.import_file(src)["sessions"]
        assert previous == dict(first, cached=True)
        assert repaired == last
        assert arrow.read_bytes() == original
        assert all(s["cached"] for s in lib.import_file(src)["sessions"])


def test_interruption_after_arrow_rename(tmp_path, monkeypatch):
    folder = tmp_path / "cache"
    src = tmp_path / "flight.bbl"
    src.write_bytes(SHORT)

    def stop(*args):
        raise KeyboardInterrupt

    with closing(importer.Library(folder)) as lib:
        with monkeypatch.context() as patch:
            patch.setattr(cache, "_stamp", stop)
            assert lib.import_batch([src])["status"] == "cancelled"
        assert lib.cache.db.execute("SELECT COUNT(*) FROM sessions").fetchone() == (0,)
        assert not lib.import_file(src)["sessions"][0]["cached"]
        assert lib.import_file(src)["sessions"][0]["cached"]
        assert len(list(folder.glob("*.arrow"))) == 1


def test_legacy_index_upgrades_without_losing_previous_reports(tmp_path):
    with closing(sqlite3.connect(tmp_path / "index.sqlite")) as db, db:
        db.execute(
            "CREATE TABLE sessions (cache_key TEXT PRIMARY KEY, source_sha256 TEXT NOT NULL, offset INTEGER NOT NULL, report TEXT NOT NULL)"
        )
        db.execute("INSERT INTO sessions VALUES ('old','hash',0,'{}')")
    for _ in range(2):
        with closing(cache.SessionCache(tmp_path)) as store:
            assert store.db.execute("PRAGMA user_version").fetchone() == (
                cache.INDEX_VERSION,
            )
            assert store.db.execute("SELECT * FROM sessions").fetchall() == [
                ("old", "hash", 0, "{}")
            ]
            assert store.get(tmp_path / "old.arrow") is None


def test_future_cache_is_left_untouched(tmp_path):
    path = tmp_path / "index.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version=999")
    original = path.read_bytes()
    with pytest.raises(ValueError, match="unsupported cache index"):
        cache.SessionCache(tmp_path)
    assert path.read_bytes() == original


def test_publication_error_is_local_and_never_advertises_missing_arrow(
    tmp_path, monkeypatch
):
    src = tmp_path / "multi.bbl"
    src.write_bytes(SHORT + LONG)
    with closing(importer.Library(tmp_path / "cache")) as lib:
        publish = lib.cache.publish

        def fail_first(temp, target, sha, offset, report):
            if offset == 0:
                raise sqlite3.OperationalError("simulated failure")
            publish(temp, target, sha, offset, report)

        monkeypatch.setattr(lib.cache, "publish", fail_first)
        result = lib.import_batch([src])
        assert result["status"] == "error"
        first, second = result["files"][0]["sessions"]
        assert first["status"] == "error" and "arrow" not in first
        assert second["frames"] == 2


def test_cooperative_cancel_during_analysis(tmp_path):
    src = tmp_path / "flight.bbl"
    src.write_bytes(LONG + SHORT)
    events = []

    def cancelled():
        return bool(events and events[-1]["status"] == "analyzing")

    folder = tmp_path / "cache"
    with closing(importer.Library(folder, cancelled=cancelled)) as lib:
        result = lib.import_batch([src], events.append)
        assert result["status"] == "cancelled"
        assert [s["status"] for s in result["files"][0]["sessions"]] == [
            "cancelled",
            "pending",
        ]
        assert not list(folder.glob("*.arrow"))


def test_advisor_cli_is_opt_in(tmp_path, monkeypatch, capsys):
    source = tmp_path / "short.bbl"
    source.write_bytes(SHORT)

    def invoke(*extra):
        monkeypatch.setattr(
            sys,
            "argv",
            ["pid-tune", "--cache", str(tmp_path / "cache"), str(source), *extra],
        )
        assert cli.main() == 0
        return json.loads(capsys.readouterr().out)["files"][0]["sessions"][0]

    assert "advisor" not in invoke()
    report = invoke("--advisor")["advisor"]
    assert len(report["cards"]) == 22 and not report["evidence"]
    assert all(c["status"] == "insufficient" for c in report["cards"])
    with pytest.raises(SystemExit):
        invoke("--yaw-objective", "preserve")

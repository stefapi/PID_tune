"""Contract checks for the Linux release rehearsal without invoking Bubblewrap."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest


@pytest.fixture
def release(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import check_release

    return check_release


def test_isolated_launch(release, monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(
        release.subprocess, "run", lambda cmd, **kw: commands.append(cmd)
    )
    binary = tmp_path / "package" / "PIDTune"
    release.run(binary, tmp_path, [], "cold")
    (cmd,) = commands
    assert "--unshare-all" in cmd and "--clearenv" in cmd
    assert cmd.count("--bind") == 1
    assert cmd[cmd.index("--bind") + 1 : cmd.index("--bind") + 3] == [
        str(tmp_path),
        "/work",
    ]
    assert cmd[cmd.index(str(release.FLIGHT)) - 1] == "--ro-bind"
    assert cmd[-3:] == ["--acceptance-dir", "/work/cold", "/input/Vol été.bbl"]
    assert "/usr" not in cmd and "/bin" not in cmd


def test_acceptance_rejects_bad_export(release, tmp_path):
    report = {
        "versions": {"core": "rc"},
        "status": "completed",
        "files": [{"sha256": "abc"}],
    }
    (tmp_path / "report.json").write_text(json.dumps(report))
    (tmp_path / "result.json").write_text("{}")
    csv = tmp_path / "samples.csv"
    header = "time [us],relative_time [us],gyro\n"
    csv.write_text(header)
    with pytest.raises(ValueError, match="CSV"):
        release.verify_export(tmp_path, "rc", "abc")
    valid = header + "".join(f"{i + 50},{i},3\n" for i in range(256))
    csv.write_text(valid)
    assert release.verify_export(tmp_path, "rc", "abc") == {}
    with pytest.raises(ValueError, match="Invalid report"):
        release.verify_export(tmp_path, "rc", "modified")
    csv.write_text(valid.replace("51,1,3", "51,0,3"))
    with pytest.raises(ValueError, match="CSV clocks"):
        release.verify_export(tmp_path, "rc", "abc")


def test_migration_compares_records_and_schema(release, tmp_path):
    path = tmp_path / "annotations.sqlite"
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.execute("CREATE TABLE notes(note TEXT)")
        db.execute("INSERT INTO notes VALUES ('initial')")
        db.execute("PRAGMA user_version=1")
        before = release.snapshot(path)
        db.execute("PRAGMA user_version=1")
        assert release.snapshot(path) == before
        db.execute("UPDATE notes SET note='changed'")
        assert release.snapshot(path) != before
        db.execute("UPDATE notes SET note='initial'")
        db.execute("ALTER TABLE notes ADD COLUMN missing INTEGER")
        assert release.snapshot(path) != before

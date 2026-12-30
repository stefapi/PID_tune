"""T25/T26. Recorded changes, competing outcomes and immutable history."""

import json
import os
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from pid_tune.advisor import verification as v
from pid_tune.blackbox.settings import resolve
from pid_tune.storage import annotations, checks, profiles


def flight(i, pid):
    s = {
        "file": f"{i}.bbl",
        "index": 1,
        "sha256": str(i) * 64,
        "offset": 0,
        "family": "2025.12.x",
        "firmware": "Betaflight 2025.12.0",
        "parameters": resolve({"rollPID": pid}, "2025.12.x"),
        "frames": 1000,
        "first_us": 0,
        "last_us": 999000,
    }
    return profiles.Flight((s["sha256"], 0), s, "same", None, None, 0)


@pytest.fixture
def pair(tmp_path, monkeypatch):
    def inspect(cache, s, cancelled, objective):
        if cancelled():
            raise InterruptedError
        ref = json.dumps(
            {"anchors": [[0, 0], [999, 999000]], "signals": ["gyroADC[0]"]}
        )
        proofs = {
            k: {
                "key": k,
                "unit": "deg/s",
                "value": x,
                "method": "test",
                "reference": ref,
            }
            for k, x in zip(
                ("inverse_dps", "error_rms"),
                (30, 8) if s["file"] == "1.bbl" else (20, 11),
                strict=True,
            )
        }
        card = {
            "rule_id": "pid.stop",
            "scope": {"axis": "roll"},
            "status": "review",
            "rule_version": "1",
            "passage_ids": [],
            "evidence_ids": list(proofs),
            "count": 1,
            "eligible": 2,
            "reason": "inspect_evidence",
        }
        return {"cards": [card], "evidence": proofs, "excluded_events": 0}, {}

    monkeypatch.setattr(v, "inspect_session", inspect)

    def disjoint(*args, **kwargs):
        raise ValueError("Aucune throttle class commune")

    monkeypatch.setattr(v.multiflight, "compare", disjoint)
    a = flight(1, "40,30,20")
    b = flight(2, "35,30,20")
    frozen = v.freeze(
        tmp_path, a, "pid.stop", "roll", "rollPID.P", -1, "Gain changé selon le pilote"
    )
    return frozen, a, b


def test_observed_tradeoff_and_limits(tmp_path, pair, monkeypatch):
    frozen, a, b = pair
    data = v.evaluate(tmp_path, frozen, a, b)
    assert "b" not in frozen and "class" in data["refusal"]
    summary = data["summary"]
    assert summary["tradeoff"] and summary["changed"] == ["rollPID.P"]
    assert summary["observed"] == [40, 35]
    assert [r["delta"] for r in summary["rows"]] == [-10, 3]
    assert all(r["state"] == "descriptive" for r in summary["rows"])
    assert "Common conditions not established" in summary["blocks"]
    assert "No qualified reference arrest" in summary["blocks"]
    # Synthetic tolerances exercise both signs. Never enable these for flight data.
    monkeypatch.setattr(v, "TOLERANCES", {"inverse_dps": 1, "error_rms": 1})
    data.update(common={"gas": [2]}, match={"rank": 1})
    s = v.summarize(data)
    assert not s["blocks"] and s["tradeoff"]
    assert [r["state"] for r in s["rows"]] == ["favorable", "unfavourable"]
    assert (
        v.indicator("inverse_dps", "deg/s", 20, 21, -1)["state"]
        == "Non- discernible deviation"
    )
    data["b"]["proofs"][0]["unit"] = "raw"
    assert v.summarize(data)["rows"][0]["delta"] is None
    data["b"]["proofs"].clear()
    assert v.summarize(data)["rows"][0]["state"] == "Indeterminate"


def test_changes_identity_and_staleness(tmp_path, pair, monkeypatch):
    frozen, a, b = pair
    with pytest.raises(ValueError, match="separate"):
        v.evaluate(tmp_path, frozen, a, a)
    with pytest.raises(InterruptedError):
        v.evaluate(tmp_path, frozen, a, b, lambda: True)
    other = replace(flight(2, "35,31,20"), uid="different")
    s = v.evaluate(tmp_path, frozen, a, other)["summary"]
    assert "Other changes observed" in s["blocks"]
    assert "Different machine or not confirmed" in s["blocks"]
    other = flight(2, "40,30,20")
    other.log["firmware"] = "Betaflight 2025.12.1"
    s = v.evaluate(tmp_path, frozen, a, other)["summary"]
    assert "Change in unverified setting" in s["blocks"]
    assert "Different or unknown Firmware" in s["blocks"]
    with pytest.raises(ValueError, match="obsolete"):
        v.evaluate(tmp_path, frozen, replace(a, correction=14), b)
    rule = v.RULE["pid.stop"]
    with monkeypatch.context() as m:
        m.setitem(v.RULE, "pid.stop", replace(rule, version="2"))
        with pytest.raises(ValueError, match="obsolete"):
            v.evaluate(tmp_path, frozen, a, b)
    key = annotations.Identity("m", "stop", "roll", 100, 2, 1)
    annotations.save(tmp_path, a.log, key, 0, annotations.Review(note="test"))
    assert v.signature(tmp_path, a) == frozen["a"]["signature"]
    annotations.save(tmp_path, a.log, key, 1, annotations.Review("excluded"))
    assert v.signature(tmp_path, a) != frozen["a"]["signature"]


def test_append_only_archive_and_conflicts(tmp_path, pair):
    frozen, a, b = pair
    data = v.evaluate(tmp_path, frozen, a, b)
    with pytest.raises(ValueError, match="Freeze"):
        checks.save(tmp_path, data)
    uid = checks.save(tmp_path, frozen)
    (first,) = checks.records(tmp_path)
    with pytest.raises(ValueError, match="fixed"):
        checks.save(
            tmp_path, data | {"criteria": data["criteria"] | {"direction": 1}}, first
        )
    with pytest.raises(ValueError, match="separately"):
        checks.save(tmp_path, data | {"a": data["a"] | {"revision": 7}}, first)
    checks.save(tmp_path, data, first)
    with pytest.raises(ValueError, match="elsewhere"):
        checks.save(tmp_path, data, first)
    latest = checks.records(tmp_path)[0]
    checks.save(tmp_path, latest.data, latest, archived=True)
    archived = checks.records(tmp_path)[0]
    assert archived.archived
    checks.save(tmp_path, archived.data, archived)
    history = checks.records(tmp_path)
    assert len(history) == 4 and history[-1] == first
    assert history[0].uid == uid and not history[0].archived
    assert history[0].data == latest.data


def test_dialog_restart_and_revision(tmp_path, pair, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from pid_tune.desktop.checks import ChecksDialog

    app = widgets.QApplication.instance() or widgets.QApplication([])
    _, a, b = pair
    d = ChecksDialog(None, tmp_path, [a, b])
    d.show()
    assert d.other.count() == 0
    d.note.setText("Test A")
    for action in (d.freeze, d.evaluate):
        action.click()
        assert d.job.wait(5000)
        app.processEvents()
    assert "Trade-off" in d.outcome.text()
    assert d.grid.item(0, 5).text() == "-10"
    assert d.proofs.count() == 4
    d.proofs.setCurrentIndex(2)
    assert d.proofs.currentData()[0] == b.key
    d.archive.click()
    d.close()
    d = ChecksDialog(None, tmp_path, [])
    d.history.setCurrentIndex(1)
    assert d.record.archived and not d.evaluate.isEnabled() and not d.jump.isEnabled()
    assert "Test A" in d.details.toPlainText()
    d.archive.click()
    d.close()
    d = ChecksDialog(None, tmp_path, [replace(a, correction=14), b])
    d.history.setCurrentIndex(1)
    assert "Obsolete" in d.status.text() and not d.evaluate.isEnabled()
    d.refresh_a.click()
    assert d.job.wait(5000)
    app.processEvents()
    assert d.record.revision == 5 and d.evaluate.isEnabled()
    d.revisions.setCurrentIndex(4)
    assert d.record.revision == 1 and not d.archive.isEnabled()
    d.jump.click()
    assert d.target[0] == a.key
    d.close()


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
def test_aos_reproducibility_and_pair_exclusion(tmp_path):
    from pid_tune.importer import Library

    root = Path(__file__).resolve().parents[1] / "data/blackbox/chirp"
    logs = []
    with closing(Library(tmp_path)) as lib:
        for name in ("20250907_aosmini_00.bbl", "20250918_aosmini_00.bbl"):
            f = lib.import_file(root / name)
            logs.append(dict(f["sessions"][0], file=name, sha256=f["sha256"]))
    profiles.register(tmp_path, logs)
    drone = profiles.save(tmp_path, profiles.Hardware("AOS Mini"))
    for flight in profiles.live_flights(tmp_path, logs):
        profiles.associate(tmp_path, flight, drone)
    a, b = profiles.live_flights(tmp_path, logs)
    checks.save(tmp_path, v.freeze(tmp_path, a, "pid.stop", "roll", "rollPID.P", -1))
    (first,) = checks.records(tmp_path)
    result = v.evaluate(tmp_path, first.data, a, b)
    assert result["match"]["anchors"] == [460058, 583605]
    assert result["summary"]["changed"] == []
    assert result["summary"]["rows"][0]["delta"] == pytest.approx(-106.1)
    assert len(result["common"]["gas"]) == 8
    checks.save(tmp_path, result, first)
    saved = checks.records(tmp_path)[0]
    assert v.evaluate(tmp_path, saved.data, a, b)["match"] == result["match"]
    stops = [
        next(
            s
            for s in v.witnesses.load(tmp_path, f.log).stops
            if s.identity.anchor == anchor
        )
        for f, anchor in zip((a, b), result["match"]["anchors"], strict=True)
    ]
    annotations.exclude_pair(tmp_path, *stops, True)
    assert v.signature(tmp_path, a) != first.data["a"]["signature"]
    assert v.signature(tmp_path, b) != result["b"]["signature"]


@pytest.mark.parametrize(
    "value,state",
    [(35, "inside"), (33, "outside"), (40, "unchanged"), (None, "unverified")],
)
def test_frozen_gain_and_cost(pair, tmp_path, monkeypatch, value, state):
    _, a, _ = pair
    b = flight(2, f"{value},30,20") if value is not None else flight(2, "")
    p = {
        "current": 40,
        "lower": 34,
        "upper": 35,
        "delta_lower": -6,
        "delta_upper": -5,
        "first_trial": 35,
        "calibration": "fixture",
        "unit": "gain",
        "minimum_effect": 2,
        "tolerances": {"rebound": 1, "d_power": 1, "margin_percent": 2},
    }

    def inspect(cache, s, cancelled, objective):
        readings = {
            k: {
                "value": x,
                "count": 2,
                "eligible": 2,
                "basis": "test",
                "method": "fixture",
                "unit": "%",
                "reference": json.dumps(
                    {"anchors": [[0, 0], [1, 1]], "signals": ["motorMargin"]}
                ),
            }
            for k, x in zip(
                v.gains.GUARDS,
                (10, 2, 2, 10) if s["file"] == "1.bbl" else (7, 2, 2, 7),
            )
        }
        return {
            "context": {"roll": {"gains": {"readings": readings}}},
            "plan": {"synthesis": {"proposals": {"rollPID.P": p}}},
            "excluded_events": 0,
        }, {}

    monkeypatch.setattr(v, "inspect_session", inspect)
    frozen = v.freeze(tmp_path, a, "gain.P", "roll", "rollPID.P", -1)
    p.update(lower=33)
    data = v.evaluate(tmp_path, json.loads(json.dumps(frozen)), a, b)
    summary = data["summary"]
    assert summary["trial"] == {
        "state": state,
        "delta": value - 40 if value is not None else None,
    }
    assert summary["tradeoff"] and summary["rows"][1]["state"] == "unfavourable"
    assert "proposal" not in data["b"]
    p.clear()
    with pytest.raises(ValueError, match="range"):
        v.freeze(tmp_path, a, "gain.P", "roll", "rollPID.P", -1)

    pytest.importorskip("PySide6")
    from pid_tune.desktop.checks import describe

    assert "34 to 35" in describe(data)

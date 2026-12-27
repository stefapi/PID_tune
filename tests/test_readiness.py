"""Overlapping blockers and incomplete evidence are independent dimensions."""

from pathlib import Path


def test_audit_counts_each_active_gain_once(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from audit_readiness import inspect_axis

    row = {
        "axis": "roll",
        "reason": "blocked",
        "blocked_by": ["mechanical/roll", "notches.rpm/roll"],
    }
    rows = [row, row | {"reason": "inactive"}, row | {"axis": "yaw"}]
    reading = {"value": 0, "count": 3, "eligible": 3}
    context = {
        "gains": {
            "readings": {"rebound": reading, "error_rms": reading | {"eligible": 4}}
        }
    }
    result = inspect_axis(
        {"plan": {"gains": {"rows": rows}}, "context": {"roll": context}}, "roll"
    )
    assert result["active"] == result["blocked"] == 1
    assert result["blockers"] == {"mechanical": 1, "notches.rpm": 1}
    assert result["measures"] == {"rebound": 0}
    assert "error_rms" in result["missing_guards"]

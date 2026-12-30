import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import study_transfer

    return study_transfer


@pytest.mark.parametrize("pid", [[40, 80, 35], [15, 20, 7], [5, 5, 5]])
def test_neighbours(model, pid):
    pid = np.array(pid)
    scales = model.local_grid(pid)
    old = model.grid(pid)
    np.testing.assert_array_equal(scales[: len(old)], old)
    assert len(np.unique(scales, axis=0)) == len(scales)
    steps = scales * pid - pid
    np.testing.assert_allclose(steps, np.rint(steps), atol=1e-10)
    assert (np.abs(steps) <= pid / 10 + 1e-10).all()
    assert (np.abs(steps[len(old) :]) <= 1.00001).all()


def test_guard(model):
    v = np.zeros((4, 8))
    v[1:, :2] = np.arange(1, 4)[:, None]
    v[1, 4] = -0.5
    v[2, 4] = -0.51
    result = SimpleNamespace(values=v, pareto=np.array([True, True, True, False]))
    assert model.guarded_choices(result)["tracking"] == 1
    v[1, 6] = -1.01
    assert model.guarded_choices(result)["tracking"] == 0


@pytest.mark.parametrize("sources", [("a", "a"), ("a", "b"), ("c",)])
def test_no_leakage(model, sources):
    plan = SimpleNamespace(
        dst=SimpleNamespace(profile=SimpleNamespace(name="b")),
        trials=[SimpleNamespace(record=SimpleNamespace(name=name)) for name in sources],
    )
    with pytest.raises(ValueError, match="independent"):
        model.transfer(plan)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_transfer(model):
    rows = list(model.study())
    assert len(rows) == 9 * 4 * 3
    for row in rows:
        assert bool(row["candidate"]) == ("test_budget" in row)
        if row["candidate"]:
            assert row["baseline_valid"]
            factor = 0.5 if row["version"] == "v12" else 1
            assert (
                np.array([row[k] for k in model.OBJECTIVES]) >= -factor * model.BUDGET
            ).all()
    import csv

    path = Path(__file__).resolve().parents[1] / "data/reference/transfer.csv"
    with path.open(newline="") as stream:
        for expected, actual in zip(csv.DictReader(stream), rows, strict=True):
            for key, value in expected.items():
                if not value:
                    assert key not in actual or not np.isfinite(actual[key])
                elif isinstance(actual[key], str):
                    assert actual[key] == value
                else:
                    assert actual[key] == pytest.approx(float(value), abs=0.00000051)


def test_audit_separates_compliance_and_benefit(model):
    from audit_transfer import audit

    row = {f"test_{key}": 1 for key in model.OBJECTIVES}
    row.update(version="trial", candidate=1, test_budget=1, preference="quiet")
    results = list(
        audit(
            [
                row,
                dict(row, test_dterm=-0.1),
                dict(row, test_budget=0),
                dict(row, candidate=0),
            ]
        )
    )
    assert results == [
        {
            "version": "trial",
            "decisions": 4,
            "changes": 3,
            "violations": 1,
            "within": 2,
            "beneficial": 1,
        }
    ]

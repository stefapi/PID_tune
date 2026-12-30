"""Experimental ranges require reviewed data, never just a matching header."""

from dataclasses import replace

import pytest

from pid_tune.advisor import filters, gains, multivol, synthesis
from pid_tune.analysis.before_after import GRID, Sample, aggregate
from pid_tune.blackbox.settings import AXES, resolve
from pid_tune.storage.profiles import Flight, Hardware

CUT = "dterm_lpf2_static_hz"


def flight(sha, d=26, hz=120):
    raw = {
        "rollPID": f"30,40,{d}",
        CUT: str(hz),
        "dterm_lpf2_type": "0",
        "pid_process_denom": "2",
        "looptime": "125",
    }
    log = {
        "sha256": sha,
        "family": "2025.12.x",
        "firmware": "Betaflight 2025.12.0-beta (9d3558c3f) FC",
        "board": "FC",
        "nominal_hz": 2000,
        "parameters": resolve(raw, "2025.12.x"),
        "capabilities": {"clock_valid": True},
        "free_flight_ranges": [[0, 1000]],
        "fields": {},
    }
    return Flight((sha, 0), log, "uid", Hardware("AOS"), None, 0)


def test_file_independence_and_isolated_changes():
    a, b = flight("a"), flight("b", 27)
    duplicate = replace(b, key=("b", 10))
    assert (
        multivol.audit([a, b, duplicate], a.key, "rollPID.D")[b.key].status
        == "duplicate"
    )
    assert multivol.recorded_step(a, flight("c"), "rollPID.D").status == "repeat"
    assert multivol.recorded_step(a, b, "rollPID.D").status == "isolated"
    assert (
        multivol.recorded_step(a, flight("c", 27, 121), "rollPID.D").status
        == "multiple"
    )
    assert multivol.recorded_step(a, flight("d", hz=121), CUT).status == "isolated"
    assert multivol.recorded_step(a, flight("e", hz=180), CUT).status == "outside"
    assert (
        multivol.recorded_step(a, replace(b, uid="x"), "rollPID.D").status == "hardware"
    )


def test_rebuild_trial_native_units_and_guards(monkeypatch):
    a, b = flight("a"), flight("b", 27)
    monkeypatch.setattr(multivol, "live_flights", lambda *_: (a, b))
    x = Sample(GRID, 5, 50, 6, 3, 1, 25, 10)
    y = replace(x, rebound=4, inverse_dps=20, noise=2)
    monkeypatch.setattr(multivol, "compare", lambda *a, **kw: aggregate([(x, y)]))

    def rebuild():
        return multivol.reviewed_trial(
            None, [a.log, b.log], "roll", "rollPID.D", validation=True, minimum_pairs=1
        )

    config, trial = rebuild()
    assert config == gains.configuration(a.log)
    assert trial.deltas == {
        "error_rms": 0,
        "d_power": -5,
        "rebound": -5,
        "margin_percent": 0,
    }
    y = replace(y, margin=0)
    with pytest.raises(ValueError, match="saturation"):
        rebuild()
    b = replace(b, key=("a", 120))
    with pytest.raises(ValueError, match="independent"):
        rebuild()


def test_filter_requires_three_axes_and_reviewed_steps(monkeypatch):
    session = flight("active").log
    cfg = gains.configuration(session)
    readings = {
        k: {"value": 3, "count": 3, "eligible": 3, "reference": "frames"}
        for k in gains.GUARDS
    }
    context = {axis: {"gains": {"readings": readings}} for axis in AXES}
    checks = {
        f"{k}/{axis}": {"status": "clear"}
        for axis in AXES
        for k in ("notches.rpm", "motors.low", "filters.attenuation", "filters.gyro")
    }
    trials = tuple(
        gains.Trial(
            f"a{i}",
            f"b{i}",
            (CUT,),
            119,
            {k: -1 if k == "d_power" else 0 for k in gains.GUARDS},
            bool(i),
        )
        for i in range(2)
    )
    rule = gains.Calibration(
        "fixture",
        cfg,
        CUT,
        {k: (1, 4) for k in gains.GUARDS},
        0.5,
        {k: 0 for k in gains.GUARDS if k != "d_power"},
        1,
        500,
        trials,
    )
    registry = {(cfg, CUT, axis): rule for axis in AXES}
    monkeypatch.setattr(filters, "QUALIFIED", registry)

    def run():
        plan = {"checks": checks, "filters": filters.analyze(session, context)}
        row = plan["filters"]["stages"][3]
        for axis in AXES:
            row["replay"][axis]["field"] = "fixture"
        filters.qualify(session, context, plan)
        plan["synthesis"] = synthesis.resolve([row])
        return plan, row["proposal"]

    plan, p = run()
    assert p["axes"] == list(AXES) and p["unit"] == "Hz" and p["first_trial"] == 119
    assert {t["axis"] for t in p["evidence"]} == set(AXES)
    registry[cfg, CUT, "pitch"] = replace(
        rule, trials=tuple(replace(t, validation=not t.validation) for t in trials)
    )
    assert run()[1] is None
    registry[cfg, CUT, "pitch"] = rule
    pytest.importorskip("PySide6")
    from pid_tune.desktop.setting_rows import filters as rows

    shown = next(r for r in rows(session, plan, "pitch") if r.key == "dterm_lpf2")
    assert shown.target == "119 Hz" and "-1 Hz" in shown.why
    checks["motors.low/yaw"]["status"] = "blocked"
    assert run()[1] is None
    checks["motors.low/yaw"]["status"] = "clear"
    registry.pop((cfg, CUT, "pitch"))
    assert run()[1] is None


def personal_sessions(cache):
    from pid_tune.storage import profiles

    sessions = [
        flight(str(i), d=d).log
        | {"frames": 2000, "offset": 0, "index": 1, "file": f"{i}.bbl"}
        for i, d in enumerate((26, 26, 26, 26, 27, 26, 27, 28))
    ]
    profiles.register(cache, sessions)
    profile = profiles.save(cache, Hardware("AOS"))
    for f in profiles.live_flights(cache, sessions):
        profiles.associate(cache, f, profile)
    return sessions


def test_personal_book_reopens_and_guards_roles(tmp_path, monkeypatch):
    from pid_tune.advisor import personal
    from pid_tune.storage import profiles

    sessions = personal_sessions(tmp_path)

    def read():
        return personal.read_book(tmp_path, sessions[0], "D", "roll")

    def record(a, b, role, minimum=5):
        book = read()
        entry = personal.measure(
            tmp_path, book, [sessions[a], sessions[b]], role, minimum
        )
        personal.save(tmp_path, book, entry)

    monkeypatch.setattr(
        personal, "paired_measures", lambda *args: (6, {k: 1.0 for k in gains.GUARDS})
    )
    with pytest.raises(ValueError, match="repeat"):
        record(3, 4, "calibration")
    with pytest.raises(ValueError, match="separate"):
        record(0, 1, "repeat")
    record(1, 2, "repeat")
    assert read().minimum == 5 and read().used == {"0", "1", "2"}
    with pytest.raises(ValueError, match="separate"):
        record(1, 4, "calibration")
    with pytest.raises(ValueError, match="protocol"):
        record(3, 4, "calibration", 3)
    record(3, 4, "calibration")
    with pytest.raises(ValueError, match="reproduce"):
        record(5, 7, "validation")
    record(5, 6, "validation")
    assert read().values("validation") == {27}
    assert len(read().entries) == 3
    assert not personal.read_book(tmp_path, sessions[0], "P", "roll").entries
    assert not personal.read_book(tmp_path, sessions[1], "D", "roll").entries
    f = profiles.live_flights(tmp_path, sessions)[6]
    profiles.associate(tmp_path, f, None)
    assert read().stale == 1 and not read().values("validation")
    assert "6" in read().used


def test_personal_filter_requires_all_axes(tmp_path, monkeypatch):
    from pid_tune.advisor import personal

    sessions = personal_sessions(tmp_path)
    book = personal.read_book(tmp_path, sessions[0], "dterm_lpf2", "pitch")

    def incomplete(cache, pair, axis, minimum, cancelled):
        if axis == "yaw":
            raise ValueError("Mesure absente")
        return 6, {}

    monkeypatch.setattr(personal, "paired_measures", incomplete)
    with pytest.raises(ValueError, match="Yaw"):
        personal.measure(tmp_path, book, sessions[1:3], "repeat", 5)
    assert not book.entries


def test_personal_dialog_progress(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from pid_tune.advisor import personal
    from pid_tune.desktop.personal import Personal

    app = widgets.QApplication.instance() or widgets.QApplication([])
    sessions = personal_sessions(tmp_path)
    view = widgets.QWidget()
    view.host = SimpleNamespace(
        cache=tmp_path, before_after=SimpleNamespace(flights=sessions)
    )
    view.session = sessions[0]
    view.axis = SimpleNamespace(currentData=lambda: "roll")
    view.rows = [SimpleNamespace(key="D", label="D", current="26")]
    view.grid = SimpleNamespace(currentRow=lambda: 0)
    monkeypatch.setattr(
        personal, "paired_measures", lambda *args: (6, {k: 1.0 for k in gains.GUARDS})
    )
    dialog = Personal(view)
    dialog.show()
    from pid_tune.desktop.gesture_check import GestureCheck
    from pid_tune.desktop.repeatability import Balance

    sample = Sample(GRID, 5, 50, 6, 3, 1, 25, 10)
    from pid_tune.analysis.stop_audit import StopDetail

    def compare(*args, audit, **kwargs):
        audit.rows = (
            StopDetail(0, 1, 200, 150, 30, ("gas",), None),
            StopDetail(1, 2, -300, 180, 40, (), 3.5),
        )
        return aggregate([(sample, sample)] * 4)

    monkeypatch.setattr(multivol, "compare", compare)
    checked = []

    def inspect_gestures(preview):
        assert preview.worker.wait(5000)
        app.processEvents()
        assert preview.details.rowCount() == 2
        preview.filter.setCurrentIndex(1)
        assert preview.details.rowCount() == 1
        assert "Throttle deviation" in preview.details.item(0, 5).text()
        preview.filter.setCurrentIndex(2)
        assert "3.500 s" in preview.details.item(0, 5).text()
        assert "twice" in preview.hint.text()
        checked.append((preview.grid.item(0, 1).text(), preview.grid.item(0, 2).text()))
        return 0

    monkeypatch.setattr(GestureCheck, "exec", inspect_gestures)
    dialog.preview.click()
    dialog.minimum.setValue(4)
    dialog.preview.click()
    assert checked == [("4 / 5", "1"), ("4 / 4", "0")]
    assert not dialog.book.entries and dialog.book.minimum is None
    dialog.minimum.setValue(5)

    def choose_pair(balance):
        balance.tabs.setCurrentIndex(2)
        finder = balance.finder
        assert finder.use.isEnabled()
        assert finder.role == ("repeat", "calibration", "validation")[i]
        if i == 0:
            finder.a.setCurrentIndex(1)
            assert finder.b.currentData() == 1
        if i == 2:
            assert finder.b.count() == 1
            assert finder.grid.item(7, 2).text() == "Other value B"
        finder.use.click()
        return balance.result()

    duplicate = replace(dialog.imported[1], key=("1", 42))
    balance = Balance(dialog)
    balance.tabs.setCurrentWidget(balance.effects)
    balance.effects.inputs["rebound"].setValue(2.5)
    assert balance.effects.save.isEnabled()
    balance.effects.save.click()
    assert not balance.effects.save.isEnabled()
    balance.finder.draw([dialog.imported[1], duplicate], "repeat", None)
    assert not balance.finder.use.isEnabled()
    assert balance.finder.b.count() == 0
    assert "second file" in balance.finder.message.text()
    balance.close()
    monkeypatch.setattr(Balance, "exec", choose_pair)
    for i in range(3):
        dialog.mode.setCurrentIndex((i + 1) % 3)
        dialog.balance.click()
        assert dialog.worker is None and len(dialog.book.entries) == i
        if i == 0:
            assert [box.currentIndex() for box in dialog.pickers] == [1, 0]
        assert dialog.mode.currentIndex() == i
        assert dialog.run.isEnabled(), dialog.message.text()
        dialog.run.click()
        assert dialog.worker.wait(5000)
        app.processEvents()
        assert dialog.grid.rowCount() == i + 1
        assert not dialog.minimum.isEnabled()
    assert "collected" in dialog.progress.text()

    assert dialog.balance.isEnabled()
    dialog.book = replace(
        dialog.book,
        entries=(
            *dialog.book.entries,
            observation("calibration", 28) | {"files": [{"sha": "x"}, {"sha": "y"}]},
        ),
    )
    balance = Balance(dialog)
    assert balance.effects.inputs["rebound"].value() == 2.5
    assert not balance.effects.inputs["rebound"].isEnabled()
    assert balance.effects.grid.item(0, 7).text() == "Insufficient data"
    assert balance.choice.currentData() == 27
    balance.tabs.setCurrentWidget(balance.ranking)
    assert balance.ranking.grid.rowCount() == 2
    assert balance.ranking.grid.item(0, 0).text() == "—"
    balance.ranking.grid.cellDoubleClicked.emit(1, 1)
    assert balance.choice.currentData() == 28
    assert balance.tabs.currentWidget() is balance.effects
    balance.choice.setCurrentIndex(0)
    assert balance.grid.rowCount() == 4
    balance.tabs.setCurrentWidget(balance.uncertainty)
    estimates = balance.uncertainty.grid
    assert estimates.horizontalHeaderItem(4).text().endswith("n = 1")
    assert estimates.item(0, 4).text() == "+1\n—"
    balance.choice.setCurrentIndex(1)
    assert estimates.horizontalHeaderItem(4).text().endswith("n = 0")
    assert estimates.item(0, 4).text() == "—"
    balance.choice.setCurrentIndex(0)
    assert "not reproduced" in balance.verdict.text()
    balance.tabs.setCurrentIndex(1)
    panel = balance.sensitivity
    assert panel.grid.rowCount() == 3
    assert "only pair" in panel.detail.text()
    assert "2.bbl" in panel.grid.item(0, 1).text()
    assert "1.bbl" in panel.grid.item(0, 2).text()
    balance.choice.setCurrentIndex(1)
    assert panel.grid.rowCount() == 0 and not panel.detail.text()
    balance.choice.setCurrentIndex(0)
    assert panel.grid.rowCount() == 3 and panel.detail.text()
    balance.choice.setCurrentIndex(1)
    assert "Incomplete" in balance.verdict.text()
    assert "validation" in balance.next_step.text()
    assert "B observed 28" in balance.plan.source
    assert "Validation A/B" in balance.plan.decision
    assert "8 files" in balance.plan.before
    assert "5 matched stops in roll" in balance.plan.during
    from pid_tune.desktop.flight_plan import FlightPlan

    opened = []

    def inspect_plan(window):
        assert not hasattr(window, "compare")
        opened.append(window.plan.text())
        return 0

    monkeypatch.setattr(FlightPlan, "exec", inspect_plan)
    balance.prepare.click()
    assert opened == [balance.plan.text()]
    balance.close()
    entries = (
        observation("repeat", 26, margin_percent=2),
        observation("repeat", 26, margin_percent=0.1),
        observation("calibration", rebound=-3),
        observation("validation", rebound=-2, margin_percent=-1),
    )
    for i, entry in enumerate(entries):
        entry["files"] = [
            {"name": f"{n}.bbl", "index": 1, "sha": str(n)}
            for n in (2 * i + 1, 2 * i + 2)
        ]
    dialog.book = replace(dialog.book, entries=entries)
    balance = Balance(dialog)
    assert not balance.tabs.isTabEnabled(2)
    assert "Fragile result" in balance.verdict.text()
    assert "Suspend" in balance.plan.decision
    assert "Motor margin" in balance.plan.before
    assert "Roll" in balance.plan.before
    assert "View checks" == balance.prepare.text()
    assert "Motor margin" in balance.sensitivity.detail.text()
    assert balance.sensitivity.grid.item(0, 3).text() == "Degradation"
    balance.close()
    dialog.close()
    view.close()


def observation(role, value=27, **changes):
    return {
        "role": role,
        "value": value,
        "results": {
            axis: {"deltas": dict.fromkeys(gains.GUARDS, 0.0) | changes}
            for axis in AXES
        },
    }


def test_review_by_value_and_independent_pair(tmp_path):
    from pid_tune.advisor.personal import read_book
    from pid_tune.advisor.repeatability import review

    book = read_book(tmp_path, personal_sessions(tmp_path)[0], "D", "roll")
    aa = observation("repeat", 26, rebound=-2, margin_percent=1)
    ab = observation("calibration", rebound=-4, margin_percent=3)
    check = observation("validation", rebound=-3, margin_percent=-1)
    other = observation("validation", 28, rebound=5)
    book = replace(book, entries=(aa, ab, other))
    assert review(book, 27).status == "missing"
    book = replace(book, entries=(*book.entries, check))
    result = review(book, 27)
    assert result.status == "repeated" and result.counts == (1, 1, 1)
    assert result.rows[0].metric == "rebound" and result.rows[0].spread == 2
    assert review(book, 28).status == "adverse"
    for extra, status in (
        (observation("repeat", 26, rebound=3), "uncertain"),
        (observation("validation", rebound=-2), "uncertain"),
        (observation("calibration", rebound=-5, margin_percent=-1.1), "adverse"),
        (observation("validation", rebound=-3, d_power=1), "adverse"),
    ):
        assert (
            review(replace(book, entries=(*book.entries, extra)), 27).status == status
        )


def test_review_filter_checks_every_axis(tmp_path):
    from pid_tune.advisor.personal import read_book
    from pid_tune.advisor.repeatability import review

    sessions = personal_sessions(tmp_path)
    book = read_book(tmp_path, sessions[0], "dterm_lpf2", "roll")
    check = observation("validation", 119, d_power=-1)
    book = replace(
        book,
        entries=(
            observation("repeat", 120),
            observation("calibration", 119, d_power=-2),
            check,
        ),
    )
    assert review(book, 119).status == "repeated"
    check["results"]["yaw"]["deltas"]["d_power"] = 0
    assert review(book, 119).status == "uncertain"
    check["results"]["yaw"]["deltas"]["error_rms"] = 1
    assert review(book, 119).status == "adverse"
    assert review(replace(book, entries=book.entries[1:]), 119).status == "missing"


def test_sensitivity_removes_whole_pairs_and_recomputes_spread(tmp_path):
    from pid_tune.advisor.personal import read_book
    from pid_tune.advisor.repeatability import review, sensitivity

    book = read_book(tmp_path, personal_sessions(tmp_path)[0], "dterm_lpf2", "roll")
    wide = observation("repeat", 120, margin_percent=2)
    bad = observation("validation", 119, d_power=-3)
    bad["results"]["yaw"]["deltas"]["margin_percent"] = -1
    book = replace(
        book,
        entries=(
            wide,
            observation("repeat", 120, margin_percent=-0.5),
            observation("calibration", 119, d_power=-2),
            observation("calibration", 119, d_power=-3),
            bad,
            observation("validation", 119, d_power=-2),
            observation("validation", 118, d_power=1),
        ),
    )
    baseline = review(book, 119)
    assert baseline.status == "repeated"
    trials = sensitivity(book, 119)
    assert len(trials) == 6 and not any(t.unsupported for t in trials)
    assert trials[0].entry is wide and trials[0].status == "adverse"
    assert [(r.axis, r.metric) for r in trials[0].changes] == [
        ("yaw", "margin_percent")
    ]
    assert all(t.status == "repeated" for t in trials[1:])
    assert review(book, 119) == baseline
    assert sensitivity(book, 118) == ()
    reduced = replace(book, entries=book.entries[1:])
    assert review(reduced, 119).status == "adverse"
    assert sensitivity(reduced, 119)[0].unsupported
    assert sensitivity(reduced, 119)[3].status == "repeated"


def test_follow_up_priority_and_remaining_files(tmp_path):
    from pid_tune.advisor.personal import read_book
    from pid_tune.advisor.repeatability import follow_up, review, sensitivity

    book = read_book(tmp_path, personal_sessions(tmp_path)[0], "D", "roll")
    aa = observation("repeat", 26, rebound=1)
    ab = observation("calibration", rebound=-3)
    val = observation("validation", rebound=-2)

    def next_step(*entries):
        current = replace(book, entries=entries)
        return follow_up(review(current, 27), sensitivity(current, 27))

    assert next_step().missing == (2, 2, 2)
    assert next_step(aa).action == "calibration"
    assert next_step(aa, ab, observation("validation", 28)).action == "validation"
    assert next_step(aa, ab, val).action == "repeat"
    assert next_step(aa, aa, ab, val).action == "calibration"
    assert next_step(aa, aa, ab, ab, val).action == "validation"
    assert next_step(aa, aa, ab, ab, val, val).action == "complete"
    assert (
        next_step(aa, aa, ab, ab, val, observation("validation", rebound=0)).action
        == "influence"
    )
    assert next_step(aa, observation("calibration", rebound=2)).action == "inspect"
    assert (
        next_step(
            aa,
            observation("repeat", 26, margin_percent=2),
            ab,
            observation("validation", margin_percent=-1),
        ).action
        == "fragile"
    )


def test_coverage_reports_all_axes_and_preserves_guards(monkeypatch):
    x = Sample(GRID, 5, 50, 6, 3, 1, 25, 10)
    y = replace(x, noise=None, margin=0)

    def compare(cache, sessions, axis, *, cancelled, margins, audit=None):
        assert margins
        if axis == "pitch":
            return aggregate([])
        if axis == "yaw":
            raise ValueError("Gyroscope absent")
        return aggregate([(x, y)])

    monkeypatch.setattr(multivol, "compare", compare)
    roll, pitch, yaw = multivol.coverage(None, [], AXES, 2)
    assert roll.count == 1 and "Second flight" in roll.issue
    assert "D-term noise" in roll.issue and "saturation" in roll.issue
    with pytest.raises(ValueError) as err:
        multivol.paired_measures(None, [], "roll", 2, lambda: False)
    assert str(err.value) == roll.issue
    assert pitch.count == 0 and yaw.count is None
    assert not roll.medians
    paired, empty, missing = multivol.coverage(None, [], AXES, None)
    assert paired.medians == ((5, 5), (50, 50), (6, 6), (None, None))
    assert not paired.issue
    assert empty.count == 0 and not empty.medians
    assert missing.count is None and not missing.medians
    assert missing.issue == "Gyroscope absent"
    with pytest.raises(InterruptedError):
        multivol.coverage(None, [], AXES, 2, lambda: True)


def test_bootstrap_whole_units_small_samples_and_ties():
    from pid_tune.advisor.uncertainty import Estimate, medians

    assert medians([], 1) == (Estimate(0),)
    assert medians([(i,) for i in range(7)], 1) == (Estimate(7, 3.0),)
    assert medians([(0.0,)] * 12, 1) == (Estimate(12, 0.0),)
    with pytest.raises(ValueError):
        medians([(float("nan"),)], 1)
    # A signed, paired linear transformation preserves the bootstrap endpoints.
    sample = [(i, 1 - 2 * i) for i in range(8)]
    assert medians(sample, 2) == (
        Estimate(8, 3.5, (1.0, 6.0)),
        Estimate(8, -6.0, (-11.0, -1.0)),
    )


def test_pair_intervals_by_role_axis_and_setting(tmp_path):
    from pid_tune.advisor.personal import ROLES, read_book
    from pid_tune.advisor.uncertainty import Estimate, pair_intervals

    book = read_book(tmp_path, personal_sessions(tmp_path)[0], "dterm_lpf2", "roll")
    entries = []
    for role, offset in zip(ROLES, (0, 10, 20), strict=True):
        for i in range(8):
            e = observation(role, 120 if role == "repeat" else 119, d_power=-offset - i)
            e["files"] = [{"sha": f"{role}-{i}-{j}"} for j in range(2)]
            e["results"]["yaw"]["deltas"]["d_power"] = i
            e["results"]["roll"]["count"] = 1000 if not i else 5
            entries.append(e)
    book = replace(book, entries=tuple(entries))
    result = pair_intervals(book, 119)
    coord = ("roll", "d_power")
    assert result["repeat"][coord] == Estimate(8, 3.5, (1, 6))
    assert result["calibration"][coord] == Estimate(8, -13.5, (-16, -11))
    assert result["validation"][coord] == Estimate(8, -23.5, (-26, -21))
    assert result["validation"]["yaw", "d_power"].median == 3.5
    assert pair_intervals(replace(book, entries=book.entries[::-1]), 119) == result
    assert pair_intervals(book, 118)["validation"][coord] == Estimate(0)

    # Overlap across phases and reuse of the reference invalidate whole pairs.
    entries[8]["files"][0]["sha"] = entries[16]["files"][1]["sha"]
    entries[0]["files"][0]["sha"] = book.reference.key[0]
    for group in pair_intervals(book, 119).values():
        assert group[coord].count == 7 and group[coord].bounds is None


def test_rebound_bootstrap_excludes_anchor_and_shared_files():
    from pid_tune.advisor.uncertainty import Estimate, rebound_interval
    from pid_tune.analysis.trends import Summary

    flights = [flight("a"), *(flight(str(i)) for i in range(8)), flight("changed", 27)]
    extra = flight("same")
    flights.extend([extra, replace(extra, key=("same", 123)), flight("empty")])
    steps = multivol.audit(flights, flights[0].key, "rollPID.D")
    paired = {f.key: Summary(100, (1000.0,)) for f in flights}
    for i in range(8):
        paired[str(i), 0] = Summary(5 + i, (float(i),))
    paired["empty", 0] = Summary(0, (None,))
    assert rebound_interval(steps, paired) == Estimate(8, 3.5, (1, 6))


def test_useful_effects_independent_replication_and_direction(tmp_path):
    from pid_tune.advisor.effects import evaluate, sign_probability
    from pid_tune.advisor.personal import ROLES, read_book
    from pid_tune.advisor.repeatability import review
    from pid_tune.advisor.uncertainty import pair_intervals

    base = read_book(tmp_path, personal_sessions(tmp_path)[0], "D", "roll")
    entries = []
    for role in ROLES:
        for i in range(8):
            gain = i if role == "repeat" else 10 + i
            e = observation(
                role,
                26 if role == "repeat" else 27,
                rebound=-gain,
                margin_percent=gain,
                d_power=gain,
                error_rms=-i / 2 if role != "repeat" else i,
            )
            e["files"] = [{"sha": f"{role}-{i}-{j}"} for j in range(2)]
            entries.append(e)
    book = replace(base, entries=tuple(entries))

    def assess(metric, minimum, comparisons=4):
        row = next(r for r in review(book, 27).rows if r.metric == metric)
        return evaluate(row, pair_intervals(book, 27), minimum, comparisons)

    assert sign_probability(8, 8, 4) == 4 / 256
    assert sign_probability(7, 8, 4) == 36 / 256
    assert sign_probability(4, 8, 4) == 1
    assert assess("rebound", 0).status == "above"
    useful = assess("rebound", 3)
    assert (useful.noise, useful.limit, useful.status) == (6, 6, "useful")
    assert useful.adjusted_p == 4 / 256
    assert assess("rebound", 10).status == "uncertain"  # equality is not a success
    assert assess("rebound", 17).status == "small"
    assert assess("rebound", 3, 16).status == "uncertain"
    assert assess("margin_percent", 9).status == "useful"
    assert assess("error_rms", 2).status == "within"
    assert assess("d_power", 100).status == "adverse"
    assert review(book, 27).status == "adverse"
    entries[-1]["results"]["roll"]["deltas"]["rebound"] = -6
    assert assess("rebound", 3).adjusted_p == 36 / 256
    assert assess("rebound", 3).status == "uncertain"
    book = replace(base, entries=tuple(entries[:-1]))
    assert assess("rebound", 3).status == "missing"
    assert assess("rebound", 3).adjusted_p is None


def test_minimums_scoped_and_locked_even_after_validation_exclusion(
    tmp_path, monkeypatch
):
    from pid_tune.advisor import effects, personal
    from pid_tune.storage import profiles

    sessions = personal_sessions(tmp_path)

    def read():
        return personal.read_book(tmp_path, sessions[0], "D", "roll")

    book = read()
    original = effects.protocol(tmp_path, book)
    limits = (1.0, 0.125, 0.0, 3.0)
    for bad in ((-1, 0, 0, 0), (0, 0), (float("nan"), 1, 1, 1)):
        with pytest.raises(ValueError):
            effects.save_minimums(tmp_path, book, original, bad)
    edited = effects.save_minimums(tmp_path, book, original, limits)
    assert effects.protocol(tmp_path, read()) == edited
    with pytest.raises(ValueError, match="changed"):
        effects.save_minimums(tmp_path, book, original, limits)
    other = personal.read_book(tmp_path, sessions[0], "P", "roll")
    assert effects.protocol(tmp_path, other) == original
    monkeypatch.setattr(
        personal, "paired_measures", lambda *args: (5, dict.fromkeys(gains.GUARDS, 0.1))
    )
    for i, role in enumerate(personal.ROLES):
        book = read()
        entry = personal.measure(
            tmp_path, book, sessions[2 * i + 1 : 2 * i + 3], role, 5
        )
        personal.save(tmp_path, book, entry)
        assert effects.protocol(tmp_path, read()).locked == (role == "validation")
    profiles.associate(tmp_path, profiles.live_flights(tmp_path, sessions)[6], None)
    book = read()
    assert book.stale == 1
    frozen = effects.protocol(tmp_path, book)
    assert frozen.locked and frozen.minimums == limits
    with pytest.raises(ValueError, match="changed"):
        effects.save_minimums(tmp_path, book, frozen, (0, 0, 0, 0))


def test_objective_weighting_grouping_and_rejections():
    from pid_tune.advisor.ranking import WEIGHTS, calibration_weights, rank
    from pid_tune.analysis.trends import Summary

    a, b, c = flight("a"), flight("b", 27), flight("c", 28)
    paired = {
        a.key: Summary(6, (5, 50, 20, 4), margin=10),
        b.key: Summary(6, (1, 25, 30, 8), margin=10),
        c.key: Summary(6, (8, 60, 10, 1), margin=10),
    }
    for goal in WEIGHTS:
        assert sum(WEIGHTS[goal]) == sum(calibration_weights(goal).values()) == 100
        result = rank([a, b, c], a.key, paired, goal)
        assert result == rank([c, b, a], a.key, paired, goal)
        assert all(r.status == "low" and -100 <= r.score <= 100 for r in result)
    assert rank([a, b, c], a.key, paired, "freestyle")[0].keys == (b.key,)
    assert rank([a, b, c], a.key, paired, "cinematic")[0].keys == (c.key,)
    assert rank([a, b, c], a.key, paired, "racing")[0].keys == (c.key,)

    same = flight("b")
    (single,) = rank([a, same], a.key, paired, "balanced")
    assert single.status == "single" and single.score is None and len(single.keys) == 2
    for extra, reason in [
        (replace(b, uid="x"), "hardware"),
        (replace(b, log=b.log | {"board": "other"}), "firmware"),
        (replace(b, log=b.log | {"parameters": {}}), "incomplete"),
    ]:
        result = rank([a, extra], a.key, paired, "balanced")
        assert result[1].status == reason and result[1].score is None

    duplicate = replace(a, key=("a", 44))
    result = rank(
        [a, duplicate, b], a.key, paired | {duplicate.key: paired[a.key]}, "racing"
    )
    assert [r.status for r in result] == ["duplicate", "duplicate", "anchor"]
    for field in (None, float("nan")):
        paired[b.key] = Summary(6, (1, field, 2, 3), margin=10)
        assert rank([a, b], a.key, paired, "racing")[1].status == "missing"
    paired[b.key] = Summary(6, (1, 1, 1, 1), margin=0)
    assert rank([a, b], a.key, paired, "racing")[0].status == "saturation"


def test_goal_bootstrap_is_by_file_and_stable_on_ties():
    from pid_tune.advisor.ranking import rank
    from pid_tune.analysis.trends import Summary

    a = flight("a")
    others = [flight(str(i), 27) for i in range(9)]
    paired = {a.key: Summary(8, (2, 20, 10, 1), margin=15)}
    for i, b in enumerate(others):
        paired[b.key] = Summary(8, (2, 20, 10 + i - 4, 1), margin=15)
    result = rank([a, *others], a.key, paired, "balanced")
    assert len(result) == 2 and result[0].score == result[1].score == 0
    assert result[0].bounds[0] < 0 < result[0].bounds[1]
    assert result[0].status == "observed" and result[1].status == "low"


def test_goal_calibration_vetoes_harm_on_any_axis(tmp_path):
    from pid_tune.advisor.effects import Protocol
    from pid_tune.advisor.personal import ROLES, read_book
    from pid_tune.advisor.ranking import candidates, ranked_candidates

    book = read_book(tmp_path, personal_sessions(tmp_path)[0], "dterm_lpf2", "roll")
    entries = []
    for role in ROLES:
        for value in (120,) if role == "repeat" else (118, 119):
            for i in range(10):
                delta = i + 1 if role == "repeat" else -i / 10
                e = observation(role, value, **dict.fromkeys(gains.GUARDS, delta))
                e["files"] = [{"sha": f"{role}-{i}-{value}-{j}"} for j in range(2)]
                if role != "repeat":
                    for axis in AXES:
                        e["results"][axis]["deltas"][
                            "rebound" if value == 118 else "error_rms"
                        ] = -20 - i
                entries.append(e)
    book = replace(book, entries=tuple(entries))
    protocol = Protocol((5, 5, 5, 5), True)
    items = candidates(book, protocol)
    assert [v.status for v in items] == ["useful", "useful"]
    assert ranked_candidates(items, "freestyle")[0] == (40, items[0])
    assert ranked_candidates(items, "racing")[0] == (70, items[1])
    assert all(
        score is None
        for score, _ in ranked_candidates(
            candidates(book, Protocol((0,) * 4, True)), "balanced"
        )
    )
    entries[-1]["results"]["yaw"]["deltas"]["margin_percent"] = -40
    injured = candidates(book, protocol)
    assert injured[1].status == "adverse"
    assert ranked_candidates(injured, "racing")[1][0] is None


def test_score_breakdown_uses_only_same_configuration_repeats():
    from pid_tune.advisor.ranking import WEIGHTS, explain, rank
    from pid_tune.analysis.trends import Summary

    active = flight("a")
    repeats = [flight(str(i)) for i in range(8)]
    b, c = flight("b", 27), flight("c", 27)
    logs = [active, *repeats, b, c]
    data = {active.key: Summary(10, (20, 20, 20, 0), margin=10)}
    for i, f in enumerate(repeats):
        data[f.key] = Summary(10, (20 + i, 20, 20 - i, 0), margin=10)
    data[b.key] = Summary(10, (10, 30, 26, 0), margin=20)
    data[c.key] = Summary(10, (30, 30, 19, 0), margin=0)
    for goal in WEIGHTS:
        groups = rank(logs, active.key, data, goal)
        details = explain(groups, active.key, data, goal, b.key)
        assert details.repeats == 8
        assert details.limits == (6, None, 6, None, None)
        p = details.points
        assert p[0] > 0 and p[1] < 0 and p[2] < 0 and p[3] == 0 and p[4] > 0
        other = explain(groups, active.key, data, goal, c.key)
        assert other.points[4] == -WEIGHTS[goal][-1]
        group = next(g for g in groups if b.key in g.keys)
        assert group.status == "saturation"
        assert group.score == round((sum(p) + sum(other.points)) / 2, 2)
        assert explain(groups, active.key, data, goal, active.key).score == 0
        assert not any(explain(groups, active.key, data, goal, repeats[0].key).limits)
    groups = rank(logs[1:], repeats[0].key, data, "balanced")
    assert explain(groups, repeats[0].key, data, "balanced", active.key) is None
    assert not any(explain(groups, repeats[0].key, data, "balanced", b.key).limits)

"""Offscreen desktop tests. Run with the optional desktop extra."""

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
widgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QEventLoop, QLocale, QTimer

from pid_tune.desktop.window import Window


@pytest.fixture(scope="module")
def app():
    return widgets.QApplication.instance() or widgets.QApplication([])


def test_language_menu_persists_for_next_launch(app, tmp_path, monkeypatch):
    from pid_tune.desktop.language import preferred

    notices = []
    monkeypatch.setattr(
        widgets.QMessageBox, "information", lambda *args: notices.append(args[-1])
    )
    window = Window(tmp_path)
    button = window.language
    assert button.text() == "EN"
    actions = {action.data(): action for action in button.menu().actions()}
    assert {code: a.text() for code, a in actions.items()} == {
        "fr": "Français",
        "en": "English",
        "de": "Deutsch",
        "es": "Español",
        "pt-BR": "Português (Brasil)",
        "ru": "Русский",
        "pl": "Polski",
        "it": "Italiano",
        "zh-CN": "简体中文",
        "ja": "日本語",
        "ko": "한국어",
    }
    for code, action in actions.items():
        if code == "en":
            continue
        action.trigger()
        assert preferred(tmp_path) == code
        if code == "fr":
            assert "prochain démarrage" in notices[-1]
        if code in {"ja", "ko"}:
            assert action.text() in notices[-1]
        button.refresh()
        assert [a.data() for a in button.menu().actions() if a.isChecked()] == [code]
    actions["en"].trigger()
    assert preferred(tmp_path) == "en"
    window.close()


@pytest.mark.parametrize(
    ("locale", "code"),
    [
        ("fr_CA", "fr"),
        ("en_US", "en"),
        ("de_AT", "de"),
        ("es_MX", "es"),
        ("pt_BR", "pt-BR"),
        ("pt_PT", "pt-BR"),
        ("ru_RU", "ru"),
        ("pl_PL", "pl"),
        ("it_CH", "it"),
        ("zh_CN", "zh-CN"),
        ("zh_SG", "zh-CN"),
        ("zh_TW", "zh-CN"),
        ("ja_JP", "ja"),
        ("ko_KR", "ko"),
        ("nl_NL", "en"),
    ],
)
def test_system_language(locale, code):
    from pid_tune.desktop.language import system_language

    assert system_language(QLocale(locale)) == code


def wait_import(window, paths):
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    window.loaded.connect(loop.quit)
    timer.start(15000)
    window.load(paths)
    loop.exec()
    window.loaded.disconnect(loop.quit)
    assert window.worker is None


def test_desktop_session_selection_and_export(app, tmp_path, monkeypatch):
    window = Window(tmp_path / "cache")
    window.show()
    assert window.welcome.isVisible()
    source = Path(__file__).resolve().parents[1] / "data/blackbox/chirp/8.bbl"
    flight = tmp_path / "vol été.bbl"
    with source.open("rb") as f:
        flight.write_bytes(f.read(15063) + b"E\xffEnd of log\x00")
    wait_import(window, [tmp_path / "absent.bbl", flight, flight])
    assert window.sessions.count() == 3
    assert window.sessions.currentRow() == 1 and window.tabs.isVisible()
    assert window.stats[2].text() == "256"
    from pid_tune.blackbox.settings import SETTINGS

    assert window.raw_settings.rowCount() == len(SETTINGS)
    assert {
        window.raw_settings.item(i, 0).text()
        for i in range(window.raw_settings.rowCount())
    } == SETTINGS.keys()
    assert not window.overview.grab().isNull()
    window.sessions.setCurrentRow(0)
    assert not window.tabs.isVisible() and window.title.text() == "Error"
    window.sessions.setCurrentRow(2)
    assert window.title.text() == "Duplicate"
    report = tmp_path / "rapport.json"
    monkeypatch.setattr(
        widgets.QFileDialog, "getSaveFileName", lambda *args: (str(report), "")
    )
    window.save.click()
    assert json.loads(report.read_text(encoding="utf-8")) == window.report
    wait_import(window, [flight])
    assert window.entries[0]["cached"]
    window.close()


def test_explorer_native_selection_and_session_change(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    root = Path(__file__).resolve().parents[1]
    paths = []
    for src, size in [
        (root / "data/blackbox/chirp/8.bbl", 15063),
        (root / "data/blackbox/good_tune.bbl", 10036),
    ]:
        path = tmp_path / src.name
        with src.open("rb") as f:
            path.write_bytes(f.read(size) + b"E\xffEnd of log\x00")
        paths.append(path)
    window = Window(tmp_path / "cache")
    window.show()
    wait_import(window, paths)
    explorer = window.explorer
    window.tabs.setCurrentWidget(explorer)
    app.processEvents()
    plot = explorer.plot
    assert "error[0]" in plot.traces.values
    assert not plot.grab().isNull()
    for x in (100, 360):
        QTest.mouseClick(plot, Qt.MouseButton.LeftButton, pos=QPoint(x, 100))
    a, b = plot.pins
    assert 0 <= a < b < 256
    explorer.between.click()
    assert plot.traces.interval(plot.start, plot.end) == (a, b + 1)
    explorer.view.setCurrentIndex(2)
    assert "motor[0]" in plot.traces.values
    assert plot.pins == [a, b] and plot.traces.interval(plot.start, plot.end) == (
        a,
        b + 1,
    )
    csv_path = tmp_path / "export.csv"
    monkeypatch.setattr(
        widgets.QMessageBox,
        "question",
        lambda *args: widgets.QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        widgets.QFileDialog, "getSaveFileName", lambda *args: (str(csv_path), "")
    )
    loop = QEventLoop()
    explorer.exported.connect(loop.quit)
    QTimer.singleShot(5000, loop.quit)
    explorer.csv.click()
    loop.exec()
    assert len(csv_path.read_text().splitlines()) == b - a + 2
    explorer.view.setCurrentIndex(0)
    window.sessions.setCurrentRow(1)
    assert plot.pins == []
    assert "setpoint[0]" in explorer.message.text()
    assert list(plot.traces.channels) == ["gyroADC[0]"]
    window.close()


def test_custom_view_survives_restart_with_missing_signal(app, tmp_path):
    from PySide6.QtCore import Qt

    from pid_tune.desktop.explorer import Explorer

    explorer = Explorer(tmp_path)
    explorer.session = {
        "fields": {
            "gyroADC[0]": {"unit": "deg/s", "raw_scale": "1"},
            "axisF[0]": {"unit": "raw", "raw_scale": "1"},
        },
        "capabilities": {"conversions": {}},
    }
    explorer.view.blockSignals(True)

    def accept():
        dialog = app.activeModalWidget()
        items = dialog.findChild(widgets.QListWidget)
        for i in range(items.count()):
            item = items.item(i)
            name = item.data(Qt.ItemDataRole.UserRole)
            item.setCheckState(
                Qt.CheckState.Checked if name == "axisF[0]" else Qt.CheckState.Unchecked
            )
        dialog.findChild(widgets.QDialogButtonBox).button(
            widgets.QDialogButtonBox.StandardButton.Ok
        ).click()

    QTimer.singleShot(0, accept)
    explorer.choose()
    assert explorer.custom == ["axisF[0]"]
    explorer.close()
    window = Window(tmp_path)
    window.show()
    log = tmp_path / "legacy.bbl"
    with (Path(__file__).resolve().parents[1] / "data/blackbox/good_tune.bbl").open(
        "rb"
    ) as f:
        log.write_bytes(f.read(10036) + b"E\xffEnd of log\x00")
    wait_import(window, [log])
    window.tabs.setCurrentWidget(window.explorer)
    window.explorer.view.setCurrentIndex(6)
    assert window.explorer.custom == ["axisF[0]"]
    assert "axisF[0]" in window.explorer.message.text()
    assert not window.explorer.csv.isEnabled()
    window.close()


def test_model_lifecycle_styles_and_incomplete_log(app, tmp_path, monkeypatch):
    from pid_tune.desktop.explorer import Explorer
    from pid_tune.desktop.views import Track

    root = Path(__file__).resolve().parents[1]
    paths = []
    for src, size in [
        (root / "data/blackbox/chirp/8.bbl", 15063),
        (root / "data/blackbox/good_tune.bbl", 10036),
    ]:
        path = tmp_path / src.name
        with src.open("rb") as f:
            path.write_bytes(f.read(size) + b"E\xffEnd of log\x00")
        paths.append(path)
    cache = tmp_path / "cache"
    window = Window(cache)
    window.show()
    wait_import(window, paths)
    ex = window.explorer
    window.tabs.setCurrentWidget(ex)
    app.processEvents()
    ex.plot.pins = [3, 22]
    ex.pin_range()
    monkeypatch.setattr(
        widgets.QInputDialog, "getText", lambda *a, **kw: ("Réglage / A", True)
    )
    ex.save_action.trigger()
    assert ex.view.currentData() == "Réglage / A"
    ex.change_model("save", "B")
    ex.change_model("rename", "réglage / a")
    assert ex.view.currentData() == "B"
    ex.change_model("rename", "Curves")

    def edit():
        d = app.activeModalWidget()
        d.set_color("#112233")
        d.manual.setChecked(True)
        d.low.setValue(20)
        d.high.setValue(10)
        d.accept()
        assert d.isVisible()
        d.low.setValue(-10)
        d.separate.setChecked(True)
        d.items.setCurrentRow(2)
        d.hidden.setChecked(True)
        d.items.insertItem(0, d.items.takeItem(1))
        d.accept()

    QTimer.singleShot(0, edit)
    ex.choose()
    assert ex.selection() == ["gyroADC[0]", "setpoint[0]"]
    assert ex.views["Curves"][1] == Track(
        "setpoint[0]", "#112233", False, True, -10, 10
    )
    assert ex.views["Réglage / A"][0].low is None
    assert ex.plot.pins == [3, 22]
    assert not ex.plot.grab().isNull()
    assert ex.plot.traces.interval(ex.plot.start, ex.plot.end) == (3, 23)
    window.sessions.setCurrentRow(1)
    assert "setpoint[0]" in ex.message.text()
    assert list(ex.plot.traces.channels) == ["gyroADC[0]"]
    assert ex.plot.styles["gyroADC[0]"].color == ex.views["Curves"][0].color
    window.close()
    reopened = Explorer(cache)
    assert reopened.views == ex.views
    reopened.view.setCurrentIndex(reopened.view.findData("Curves"))
    reopened.change_model("delete")
    assert set(Explorer(cache).views) == {"", "Réglage / A"}
    reopened.close()


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
def test_aos_mini_model_and_native_csv(app, tmp_path):
    import csv
    from contextlib import closing
    from time import perf_counter

    import numpy as np
    import pyarrow as pa

    from pid_tune import importer
    from pid_tune.desktop.explorer import Explorer

    source = (
        Path(__file__).resolve().parents[1]
        / "data/blackbox/chirp/20250907_aosmini_00.bbl"
    )
    with closing(importer.Library(tmp_path, None)) as lib:
        report = lib.import_file(source)
        (session,) = report["sessions"]
        session = dict(session, file=source.name, sha256=report["sha256"])
    ex = Explorer(tmp_path)
    ex.resize(1080, 620)
    ex.bind(session)
    ex.show()
    app.processEvents()
    assert ex.begin.value() == 0
    ex.begin.setValue((198158000 - session["first_us"]) / 1e6)
    ex.span.setValue(300)
    ex.apply.click()
    plot = ex.plot
    plot.pins = [plot.sample(100), plot.sample(400)]
    pins = plot.pins.copy()
    start = perf_counter()
    ex.view.setCurrentIndex(2)
    assert not plot.grab().isNull()
    elapsed = perf_counter() - start
    ex.change_model("save", "Moteurs AOS")
    data = plot.traces
    assert plot.pins == pins and pins[1] > pins[0]
    assert (plot.start, plot.end) == (198158000, 198458000)
    assert data.export(tmp_path / "aos.csv", plot.start, plot.end) == 601
    with (tmp_path / "aos.csv").open(encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert len(rows) == 602
    assert [rows[i][0] for i in (1, -1)] == ["198158323", "198457950"]
    with pa.memory_map(str(tmp_path / session["arrow"]), "r") as arrow:
        table = pa.ipc.open_file(arrow).read_all()
        times = table.column("time").to_numpy()
        mask = (times >= 198158000) & (times < 198458000)
        for i, k in enumerate(data.channels, 2):
            if k in table.column_names:
                np.testing.assert_array_equal(
                    [float(row[i]) for row in rows[1:]],
                    table.column(k).to_numpy()[mask],
                )
    footprint = data.time.nbytes + sum(arr.nbytes for arr in data.values.values())
    print(
        f"AOS Mini {len(data.channels)} channels: {elapsed * 1000:.1f} ms, {footprint / 2**20:.1f} MiB in arrays"
    )
    reference = ex.reference()
    segments = session["flight_segments"]
    ex.show_frames(segments[0]["start"], segments[0]["end"])
    ex.step_segment(1)
    assert ex.strip.selection == (segments[1]["start"], segments[1]["end"])
    ex.step_segment(-1)
    assert ex.strip.selection == (segments[0]["start"], segments[0]["end"])
    ex.restore(reference)
    assert ex.reference() == reference
    ex.remember()
    ex.close()
    reopened = Explorer(tmp_path)
    reopened.bind(session)
    reopened.show()
    assert reopened.views["Moteurs AOS"] == ex.views["Moteurs AOS"]
    assert reopened.reference() == reference
    check_maneuver_navigation(reopened)
    check_chirp_navigation(reopened, app)
    check_noise_navigation(reopened)
    check_event_navigation(reopened, app)
    check_diagnostics(reopened, app)
    check_advisor(reopened, app)
    check_event_reviews(reopened, app)
    reopened.close()


def test_segment_navigation_reference_and_restart(app, tmp_path):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    root = Path(__file__).resolve().parents[1]
    paths = []
    for src, size in [
        (root / "data/blackbox/chirp/8.bbl", 15063),
        (root / "data/blackbox/good_tune.bbl", 10036),
    ]:
        path = tmp_path / src.name
        with src.open("rb") as f:
            path.write_bytes(f.read(size) + b"E\xffEnd of log\x00")
        paths.append(path)
    cache = tmp_path / "cache"
    window = Window(cache)
    window.show()
    wait_import(window, paths)
    ex = window.explorer
    QTest.mouseClick(window.overview, Qt.MouseButton.LeftButton, pos=QPoint(1, 12))
    assert window.tabs.currentWidget() == ex
    segment = ex.session["flight_segments"][0]
    assert ex.strip.selection == (segment["start"], segment["end"])
    ex.show_frames(20, 35)
    window.tabs.setCurrentWidget(window.segments)
    window.segments.cellActivated.emit(0, 1)
    assert ex.strip.selection == (segment["start"], segment["end"])
    assert window.tabs.currentWidget() == ex
    QTest.mousePress(ex.strip, Qt.MouseButton.LeftButton, pos=QPoint(200, 10))
    QTest.mouseRelease(ex.strip, Qt.MouseButton.LeftButton, pos=QPoint(30, 10))
    assert (
        ex.strip.selection
        == window.overview.selection
        == (ex.strip.frame(30), ex.strip.frame(200) + 1)
    )
    ex.axis.setCurrentIndex(1)
    ex.change_model("save", "Trial")
    ex.plot.pins = [20, 32]
    ex.pin_range()
    assert "B − A" in ex.readout.toolTip()
    ex.copy_reference()
    copied = app.clipboard().text()
    assert json.loads(copied)["file"] == paths[0].name
    ex.change_model("delete")
    ex.plot.reset()
    ex.restore(copied)
    assert ex.view.currentText() == "Reference"
    assert ex.plot.pins == [20, 32]
    assert ex.strip.selection == (20, 33)
    window.sessions.setCurrentRow(1)
    ex.restore(copied)
    assert "incompatible" in ex.message.text()
    assert not ex.plot.pins
    ex.view.setCurrentIndex(2)
    window.sessions.setCurrentRow(0)
    assert ex.strip.selection == (20, 33)
    assert "gyroADC[1]" in ex.plot.traces.channels
    window.close()
    renamed = paths[0].rename(tmp_path / "vol renommé.bbl")
    window = Window(cache)
    window.show()
    wait_import(window, [renamed])
    ex = window.explorer
    window.tabs.setCurrentWidget(ex)
    assert ex.strip.selection == (20, 33)
    assert ex.plot.pins == [20, 32]
    assert ex.axis.currentIndex() == 1
    assert "gyroADC[1]" in ex.plot.traces.channels
    assert not ex.plot.grab().isNull()
    window.close()


def test_navigation_during_second_import(app, tmp_path, monkeypatch):
    from threading import Event

    from pid_tune.desktop.details import Coverage
    from pid_tune.desktop.window import ImportThread

    path = tmp_path / "first.bbl"
    source = Path(__file__).resolve().parents[1] / "data/blackbox/chirp/8.bbl"
    with source.open("rb") as f:
        path.write_bytes(f.read(15063) + b"E\xffEnd of log\x00")
    window = Window(tmp_path / "cache")
    window.show()
    wait_import(window, [path])
    ex = window.explorer
    window.tabs.setCurrentWidget(ex)
    entered, release = Event(), Event()
    original = ImportThread.run

    def delayed(thread):
        entered.set()
        release.wait(5)
        original(thread)

    monkeypatch.setattr(ImportThread, "run", delayed)
    loop = QEventLoop()
    window.loaded.connect(loop.quit)
    window.load([path])
    try:
        assert entered.wait(2)
        ex.view.setCurrentIndex(2)
        ex.show_frames(5, 42)
        assert window.worker.isRunning() and ex.strip.selection == (5, 42)
        data = ex.plot.traces
        dialog = Coverage(ex, data, ex.plot.start, ex.plot.end)
        assert "37 / 37" in dialog.info.text() and "Hz" in dialog.info.text()
        dialog.close()
        assert not ex.plot.grab().isNull()
    finally:
        release.set()
        QTimer.singleShot(5000, loop.quit)
        loop.exec()
    assert window.worker is None and ex.strip.selection == (5, 42)
    assert ex.view.currentIndex() == 2
    window.close()


@pytest.fixture
def two_flights(app, tmp_path):
    root = Path(__file__).resolve().parents[1]
    flights = []
    for src, size in [
        (root / "data/blackbox/chirp/8.bbl", 15063),
        (root / "data/blackbox/good_tune.bbl", 10036),
    ]:
        path = tmp_path / src.name
        with src.open("rb") as f:
            path.write_bytes(f.read(size) + b"E\xffEnd of log\x00")
        flights.append(path)
    originals = [f.read_bytes() for f in flights]
    window = Window(tmp_path / "cache")
    window.show()
    wait_import(window, [flights[0]])
    window.tabs.setCurrentWidget(window.explorer)
    window.explorer.show_frames(5, 25)
    yield window, flights
    window.close()
    assert [f.read_bytes() for f in flights] == originals


def run_csv(ex):
    loop = QEventLoop()
    ex.exported.connect(loop.quit)
    QTimer.singleShot(5000, loop.quit)
    ex.export()
    loop.exec()
    ex.exported.disconnect(loop.quit)
    assert ex.writer is None


@pytest.mark.parametrize("stage", ["confirm", "path"])
def test_csv_keeps_confirmed_flight_and_interval(
    two_flights, tmp_path, monkeypatch, stage
):
    window, flights = two_flights
    ex = window.explorer
    expected = tmp_path / "expected.csv"
    data = ex.plot.traces
    assert data.export(expected, ex.plot.start, ex.plot.end) == 20
    output = tmp_path / "confirmed.csv"

    def confirm(parent, title, preview):
        assert "20 native frames" in preview and "5 columns" in preview
        if stage == "confirm":
            wait_import(window, [flights[1]])
        return widgets.QMessageBox.StandardButton.Yes

    def choose(*args):
        if stage == "path":
            wait_import(window, [flights[1]])
        return str(output), ""

    monkeypatch.setattr(widgets.QMessageBox, "question", confirm)
    monkeypatch.setattr(widgets.QFileDialog, "getSaveFileName", choose)
    run_csv(ex)
    assert ex.session["file"] == flights[1].name
    assert output.read_bytes() == expected.read_bytes()
    assert ex.strip.selection == (0, 256)


def test_locked_csv_keeps_previous_file_and_allows_retry(
    two_flights, tmp_path, monkeypatch
):
    window, flights = two_flights
    ex = window.explorer
    output = tmp_path / "flight.csv"
    output.write_bytes(b"old")
    monkeypatch.setattr(
        widgets.QMessageBox,
        "question",
        lambda *_: widgets.QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        widgets.QFileDialog, "getSaveFileName", lambda *_: (str(output), "")
    )
    before = set(tmp_path.iterdir())

    def denied(self, target):
        assert target == output
        raise PermissionError("locked")

    with output.open("rb"), monkeypatch.context() as patch:
        if os.name != "nt":
            # POSIX allows replacing an open file. Reproduce the Windows error.
            patch.setattr(Path, "replace", denied)
        run_csv(ex)
    assert "Unable to write" in ex.message.text()
    assert flights[0].name in ex.message.text()
    assert output.read_bytes() == b"old" and set(tmp_path.iterdir()) == before
    assert ex.csv.isEnabled()
    run_csv(ex)
    assert len(output.read_bytes().splitlines()) == 21


@pytest.mark.parametrize(
    "operation", ["choose", "save", "rename", "delete", "coverage"]
)
def test_stale_dialog_cannot_edit_new_flight(two_flights, monkeypatch, operation):
    from pid_tune.desktop.details import Coverage
    from pid_tune.desktop.views import ChannelDialog, tracks

    window, flights = two_flights
    ex = window.explorer
    ex.change_model("save", "Premier")
    views = ex.views.copy()

    def change_session(*args, **kwargs):
        wait_import(window, [flights[1]])

    def edit(dialog):
        change_session()
        dialog.result_tracks = tracks(["axisF[0]"])
        return True

    def rename(*args, **kwargs):
        change_session()
        return "Nouveau nom", True

    def delete(*args):
        change_session()
        return widgets.QMessageBox.StandardButton.Yes

    def coverage(dialog):
        change_session()
        dialog.target = (0, 10)
        return True

    monkeypatch.setattr(ChannelDialog, "exec", edit)
    monkeypatch.setattr(Coverage, "exec", coverage)
    monkeypatch.setattr(widgets.QInputDialog, "getText", rename)
    monkeypatch.setattr(widgets.QMessageBox, "question", delete)
    if operation == "choose":
        ex.choose()
    elif operation == "coverage":
        ex.inspect_channels()
    else:
        ex.manage_model(operation)
    assert ex.session["file"] == flights[1].name
    assert ex.views == views
    assert ex.strip.selection == (0, 256)
    assert "operation cancelled" in ex.message.text()


def test_json_snapshot_and_failed_write(two_flights, tmp_path, monkeypatch):
    window, flights = two_flights
    original = window.report
    output = tmp_path / "report.json"

    def select(*args):
        wait_import(window, [flights[1]])
        return str(output), ""

    monkeypatch.setattr(widgets.QFileDialog, "getSaveFileName", select)
    window.export()
    assert window.report != original
    assert json.loads(output.read_text(encoding="utf-8")) == original
    before = output.read_bytes()
    names = set(tmp_path.iterdir())

    def fail(report, out, **kwargs):
        out.write("partial")
        raise OSError("disk full")

    messages = []
    monkeypatch.setattr(json, "dump", fail)
    monkeypatch.setattr(
        widgets.QMessageBox, "warning", lambda *args: messages.append(args[-1])
    )
    window.export()
    assert messages == ["disk full"]
    assert output.read_bytes() == before and set(tmp_path.iterdir()) == names


def test_settings_error_preserves_models_and_retries_positions(
    two_flights, tmp_path, monkeypatch
):
    from PySide6.QtCore import QSettings

    from pid_tune.desktop.views import ChannelDialog, load_views, tracks

    window, flights = two_flights
    ex = window.explorer
    ex.change_model("save", "Before")
    original = ex.views.copy()
    key = ex.position_key()
    reference = ex.reference()

    def edit(dialog):
        dialog.result_tracks = tracks(["gyroADC[2]"])
        return True

    monkeypatch.setattr(ChannelDialog, "exec", edit)

    def cancel(*args):
        return widgets.QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(widgets.QMessageBox, "warning", cancel)
    with monkeypatch.context() as failure:
        failure.setattr(QSettings, "status", lambda _: QSettings.Status.AccessError)
        ex.choose()
        assert "Unable to write" in ex.message.text()
        ex.change_model("delete")
        assert ex.views == original
        wait_import(window, [flights[1]])
        assert window.position_warning.isVisible()
        assert ex.unsaved[key] == reference
        wait_import(window, [flights[0]])
        assert ex.reference() == reference
        assert not window.close()
        assert window.isVisible()
    assert ex.remember()
    assert not window.position_warning.isVisible()
    assert ex.settings.value(key) == reference
    assert load_views(ex.settings) == original and not ex.unsaved


def test_settings_real_write_failure_and_recovery(app, tmp_path):
    from PySide6.QtCore import QSettings

    from pid_tune.desktop.views import write_settings

    parent = tmp_path / "blocked"
    parent.write_bytes(b"untouched")
    settings = QSettings(str(parent / "explorer.ini"), QSettings.Format.IniFormat)
    assert not write_settings(settings, {"views/v1": "unpublished"})
    assert parent.read_bytes() == b"untouched"
    assert not settings.contains("views/v1")
    parent.rename(tmp_path / "moved")
    parent.mkdir()
    assert write_settings(settings, {"positions/v1/flight": "position"})
    assert settings.value("positions/v1/flight") == "position"
    assert not settings.contains("views/v1")


def test_reference_does_not_follow_edited_model(two_flights, monkeypatch):
    from pid_tune.desktop.views import ChannelDialog, tracks

    window, _ = two_flights
    ex = window.explorer
    ex.change_model("save", "Pilotage")
    ex.plot.pins = [6, 20]
    old = ex.reference()
    before = ex.selection()

    def edit(dialog):
        dialog.result_tracks = tracks(["motor[0]"])
        return True

    monkeypatch.setattr(ChannelDialog, "exec", edit)
    ex.choose()
    assert ex.selection() == ["motor[0]"]
    ex.plot.reset()
    ex.restore(old)
    assert ex.selection() == before and ex.plot.pins == [6, 20]
    assert ex.strip.selection == (5, 25)
    assert ex.views["Pilotage"] == tracks(["motor[0]"])


def test_drop_local_batch_while_exploring(two_flights):
    from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent

    window, flights = two_flights
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path)) for path in reversed(flights)])
    pos = QPoint(10, 10)
    args = (
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    enter = QDragEnterEvent(pos.toPointF(), *args)
    widgets.QApplication.sendEvent(window, enter)
    assert enter.isAccepted()
    loop = QEventLoop()
    window.loaded.connect(loop.quit)
    QTimer.singleShot(10000, loop.quit)
    drop = QDropEvent(pos.toPointF(), *args)
    widgets.QApplication.sendEvent(window, drop)
    assert drop.isAccepted() and drop.dropAction() == Qt.DropAction.CopyAction
    loop.exec()
    assert window.worker is None
    assert [s["file"] for s in window.entries] == [f.name for f in reversed(flights)]
    window.sessions.setCurrentRow(1)
    assert window.explorer.strip.selection == (5, 25)


def run_tracking(panel):
    loop = QEventLoop()
    panel.finished.connect(loop.quit)
    QTimer.singleShot(5000, loop.quit)
    panel.analyze.click()
    assert panel.worker is not None
    loop.exec()
    panel.finished.disconnect(loop.quit)
    assert panel.worker is None and panel.result is not None


def test_tracking_peak_filters_and_session_change(two_flights):
    window, flights = two_flights
    panel = window.pid
    ex = window.explorer
    ex.plot.pins = [6, 20]
    original = ex.reference()
    window.tabs.setCurrentWidget(panel)
    run_tracking(panel)
    assert panel.result.reference == original
    assert panel.result.free_us > 0
    peak = panel.result.axes[1].metrics.peak_frame
    assert 5 <= peak < 25
    assert panel.table.item(1, 3).text() != "—"
    assert not panel.grab().isNull()
    panel.table.cellClicked.emit(1, 3)
    assert window.tabs.currentWidget() == ex
    assert ex.axis.currentIndex() == 1 and ex.plot.pins == [peak]
    ex.plot.reset()
    window.tabs.setCurrentWidget(panel)
    assert panel.result.reference == original
    panel.back.click()
    assert ex.reference() == original
    window.tabs.setCurrentWidget(panel)
    panel.bounds[2].setValue(9000)
    assert panel.result is None
    run_tracking(panel)
    assert all(r.blockers == ("filtered",) for r in panel.result.axes)
    panel.reset_filters()
    assert panel.result is None and panel.table.item(0, 3) is None
    wait_import(window, [flights[1]])
    run_tracking(panel)
    assert all(r.metrics is None for r in panel.result.axes)
    assert "Field absent" in panel.table.item(0, 1).text()


def test_tracking_ignores_outdated_worker(two_flights, monkeypatch):
    from threading import Event

    from pid_tune.desktop import tracking as module

    window, flights = two_flights
    panel = window.pid
    window.tabs.setCurrentWidget(panel)
    ready, release = Event(), Event()
    original = module.tracking

    def delay(*args):
        result = original(*args)
        ready.set()
        release.wait(5)
        return result

    monkeypatch.setattr(module, "tracking", delay)
    loop = QEventLoop()
    panel.finished.connect(loop.quit)
    panel.analyze.click()
    try:
        assert ready.wait(2)
        wait_import(window, [flights[1]])
    finally:
        release.set()
        QTimer.singleShot(5000, loop.quit)
        loop.exec()
    assert panel.worker is None and panel.result is None and panel.inputs.isEnabled()
    assert not panel.back.isEnabled()


def test_response_dialog_and_native_window(two_flights, monkeypatch):
    from dataclasses import replace

    import numpy as np

    from pid_tune.analysis.response import reconstruct, welch
    from pid_tune.desktop.response import ResponseDialog

    window, _ = two_flights
    panel = window.pid
    window.tabs.setCurrentWidget(panel)
    run_tracking(panel)
    initial = panel.result
    dialog = ResponseDialog(panel, initial)
    assert "Insufficient duration" in dialog.info.text()
    assert dialog.table.item(0, 2).text() == "—"
    assert not dialog.open_button.isEnabled()
    dialog.close()

    rate = 2000
    x = np.random.default_rng(42).standard_normal(60000)
    t = np.arange(200) / rate
    impulse = np.exp(-90 * t) * np.sin(200 * t)
    y = np.convolve(x, np.r_[np.zeros(6), impulse / impulse.sum()])[: len(x)]
    response = reconstruct(
        welch(np.arange(len(x)) * 500, x, y, np.ones(len(x) - 1, bool), rate)
    )
    axis = replace(initial.axes[0], response=response)
    dialog = ResponseDialog(panel, replace(initial, axes=(axis, *initial.axes[1:])))
    dialog.show()
    assert "rise time" in dialog.info.text()
    assert dialog.windows.count() == 116
    assert dialog.bode.plot.lines
    for i in range(4):
        dialog.tabs.setCurrentIndex(i)
        assert not dialog.grab().isNull()
    dialog.axis.setCurrentIndex(1)
    assert not dialog.open_button.isEnabled() and dialog.windows.count() == 0
    assert "rise time" not in dialog.info.text()
    assert not dialog.bode.plot.lines
    dialog.close()

    from pid_tune.desktop.comparison import ComparisonDialog

    measured = replace(initial, axes=(axis, *initial.axes[1:]))
    overlay = ComparisonDialog(panel, measured, replace(measured))
    overlay.show()
    assert len(overlay.step.lines) == 2
    for tab in range(3):
        overlay.tabs.setCurrentIndex(tab)
        assert not overlay.grab().isNull()
        if tab == 1:
            assert "Complex" in overlay.info.text()
    overlay.mode.setCurrentIndex(0)
    assert (
        len(overlay.step.lines) == 1 and "Insufficient duration" in overlay.info.text()
    )
    overlay.close()

    # Inject synthetic 64-sample windows to verify navigation on a short fixture.
    s = welch(
        np.arange(128) * 7812.5, x[:128], y[:128], np.ones(127, bool), 128, first=5
    )
    panel.result = replace(
        initial,
        axes=(
            initial.axes[0],
            replace(initial.axes[1], response=reconstruct(s)),
            initial.axes[2],
        ),
    )

    def select(dialog):
        dialog.axis.setCurrentIndex(1)
        dialog.windows.setCurrentIndex(1)
        dialog.open_button.click()
        return dialog.result()

    monkeypatch.setattr(ResponseDialog, "exec", select)
    panel.open_response()
    assert window.tabs.currentWidget() == window.explorer
    assert window.explorer.axis.currentIndex() == 1
    assert window.explorer.strip.selection == (37, 101)


def test_contributions_dialog_returns_to_native_frames(two_flights, monkeypatch):
    from dataclasses import replace

    import numpy as np

    from pid_tune.analysis.contributions import contributions
    from pid_tune.desktop.contributions import ContributionsDialog

    window, _ = two_flights
    panel = window.pid
    ex = window.explorer
    window.tabs.setCurrentWidget(panel)
    run_tracking(panel)
    assert panel.details.isEnabled()
    x = np.zeros(19)
    x[5:] = 120
    d = contributions(
        np.arange(19) * 1000, 5, x, x, np.ones(18, dtype=bool), {"F": x}, {}, 1000, 80
    )
    initial = panel.result
    panel.result = replace(
        initial, axes=(replace(initial.axes[0], contributions=d), *initial.axes[1:])
    )

    def inspect(dialog):
        assert dialog.terms.item(3, 1).text() == "Active"
        assert dialog.events.item(0, 2).text() == "9–10"
        assert not dialog.grab().isNull()
        for i in (1, 2, 3):
            dialog.kind.setCurrentIndex(i)
            assert not dialog.open_button.isEnabled()
        dialog.kind.setCurrentIndex(0)
        dialog.open_button.click()
        return dialog.result()

    monkeypatch.setattr(ContributionsDialog, "exec", inspect)
    panel.open_details()
    assert window.tabs.currentWidget() == ex
    assert ex.plot.traces.interval(ex.plot.start, ex.plot.end) == (9, 11)


def test_comparison_pin_filters_navigation_and_session(two_flights, monkeypatch):
    from pid_tune.desktop.comparison import ComparisonDialog

    window, flights = two_flights
    panel = window.pid
    window.tabs.setCurrentWidget(panel)
    run_tracking(panel)
    initial = panel.result
    panel.pin.click()
    assert panel.baseline is initial
    panel.bounds[3].setValue(9000)
    assert panel.baseline is initial and not panel.compare.isEnabled()
    run_tracking(panel)

    def inspect(dialog):
        assert dialog.mode.count() == 4 and dialog.mode.currentIndex() == 1
        assert "9000" in dialog.context.text()
        assert len(dialog.measured.lines) == 2
        dialog.solo.click()
        dialog.source.setCurrentIndex(1)
        assert len(dialog.measured.lines) == 1
        dialog.mode.setCurrentIndex(0)
        dialog.solo.click()
        assert len(dialog.measured.lines) == 3
        dialog.mode.setCurrentIndex(2)
        assert not dialog.step.lines
        dialog.tabs.setCurrentIndex(2)
        assert "Insufficient duration" in dialog.info.text()
        dialog.open_peak.click()
        return dialog.result()

    monkeypatch.setattr(ComparisonDialog, "exec", inspect)
    panel.compare.click()
    ex = window.explorer
    assert window.tabs.currentWidget() == ex
    assert ex.axis.currentIndex() == 1
    assert ex.plot.pins == [initial.axes[1].metrics.peak_frame]
    trace = initial.axes[1].trace
    assert ex.strip.selection == (trace.first, trace.first + len(trace.gyro))
    wait_import(window, [flights[1]])
    assert panel.baseline is None and not panel.compare.isEnabled()


def test_advisor_evidence_navigation_and_missing_radio(two_flights, monkeypatch):
    from pid_tune.desktop.evidence import EvidenceDialog

    window, _ = two_flights
    panel = window.pid
    window.tabs.setCurrentWidget(panel)
    run_tracking(panel)
    assert panel.proofs.isEnabled()

    def inspect(dialog):
        for i in range(5):
            dialog.family.setCurrentIndex(i)
            dialog.axis.setCurrentIndex(i % 3)
            assert not dialog.grab().isNull()
        assert "RC command absent" in dialog.limits.text()
        assert not dialog.open_button.isEnabled()
        dialog.family.setCurrentIndex(0)
        dialog.axis.setCurrentIndex(1)
        dialog.table.setCurrentCell(2, 0)
        assert "axisP[1]" in dialog.origin.text()
        assert dialog.open_button.isEnabled()
        dialog.open_button.click()
        return dialog.result()

    monkeypatch.setattr(EvidenceDialog, "exec", inspect)
    panel.proofs.click()
    ex = window.explorer
    assert window.tabs.currentWidget() == ex
    assert (ex.axis.currentIndex(), ex.view.currentIndex()) == (1, 1)
    assert ex.strip.selection == tuple(
        panel.result.axes[1].evidence[0].context[0].ranges[0]
    )
    panel.bounds[2].setValue(1)
    assert not panel.proofs.isEnabled()


def run_noise(panel):
    loop = QEventLoop()
    panel.finished.connect(loop.quit)
    panel.run_button.click()
    QTimer.singleShot(10000, loop.quit)
    loop.exec()
    panel.finished.disconnect(loop.quit)
    assert panel.worker is None


def test_noise_short_selection(two_flights):
    window, _ = two_flights
    panel = window.noise
    window.tabs.setCurrentWidget(panel)
    run_noise(panel)
    assert "No full window" in panel.summary.text()
    assert not panel.jump.isEnabled() and panel.result is None


def check_noise_navigation(ex):
    import numpy as np
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from pid_tune.desktop.noise import NoisePanel

    ex.plot.reset()
    panel = NoisePanel(ex)
    panel.resize(950, 620)
    panel.show()
    run_noise(panel)
    n = panel.result
    assert len(n.starts) == 2013 and n.size == 500
    assert n.band(20, 90).mean() == pytest.approx(7.926438, abs=0.00001)
    for tab in (1, 2, 0):
        panel.tabs.setCurrentIndex(tab)
        assert not panel.grab().isNull()
    area = panel.map.area()
    QTest.mouseClick(panel.map, Qt.MouseButton.LeftButton, pos=area.center())
    assert "selected pixel" in panel.legend.text()
    panel.high.setValue(2000)
    assert not panel.jump.isEnabled() and "Nyquist" in panel.readout.text()
    panel.high.setValue(120)
    panel.strong.click()
    panel.jump.click()
    i = panel.window_box.value() - 1
    assert ex.strip.selection == (n.starts[i], n.starts[i] + n.size)
    key = "bandPower(20,120):gyroADC[0]"
    assert ex.plot.traces.values[key][ex.plot.pins[0]] == pytest.approx(panel.power[i])
    ref = ex.reference()
    ex.view.setCurrentIndex(0)
    ex.restore(ref)
    assert key in ex.plot.traces.values
    assert np.isfinite(ex.plot.traces.values[key]).any()
    from pid_tune.desktop.regimes import RegimeDialog

    assert panel.regimes.isEnabled()
    from pid_tune.storage import profiles

    profiles.register(ex.cache, [ex.session])
    _, (flight,) = profiles.library(ex.cache)
    assert flight.recorded == 12
    profiles.correct(ex.cache, flight, 14)
    original = panel.conditions

    def choose(dialog):
        assert dialog.poles.value() == 14
        dialog.mode.setCurrentIndex(1)
        assert dialog.grid.mode == "rpm"
        assert not dialog.grab().isNull()
        dialog.open_button.click()
        return dialog.result()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(RegimeDialog, "exec", choose)
        panel.open_regimes()
    assert panel.conditions is original and original.poles == 12 and panel.result is n
    _, (flight,) = profiles.library(ex.cache)
    profiles.correct(ex.cache, flight, None)
    assert "eRPM[0]" in ex.selection()
    j = panel.window_box.value() - 1
    assert ex.strip.selection == (n.starts[j], n.starts[j] + n.size)
    from pid_tune.desktop.filtering import FilterDialog

    assert panel.compare_button.isEnabled()
    pair = panel.pair
    assert len(pair.rows) == 2013
    np.testing.assert_allclose(pair.after, n.psd.mean(axis=0))
    assert np.isfinite(pair.delay_ms).sum() == 21
    assert pair.delay_ms[10] == pytest.approx(1.303, abs=0.001)

    def choose_pair(dialog):
        dialog.show()
        for tab in range(3):
            dialog.tabs.setCurrentIndex(tab)
            assert not dialog.grab().isNull()
        dialog.zoom.setCurrentIndex(1)
        dialog.bin.setValue(10)
        assert "Regression" in dialog.readout.text()
        dialog.overlay.click()
        assert not dialog.response.markers
        dialog.bin.setValue(0)
        assert "Nyquist" in dialog.readout.text()
        dialog.source.setValue(3)
        dialog.open_button.click()
        return dialog.result()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(FilterDialog, "exec", choose_pair)
        panel.compare_button.click()
    assert ex.strip.selection == (n.starts[2], n.starts[2] + n.size)
    assert {"gyroADC[0]", "gyroUnfilt[0]"} <= set(ex.selection())
    panel.signal.setCurrentIndex(panel.signal.findData("axisD[0]"))
    assert not panel.compare_button.isEnabled() and panel.pair is None
    panel.close()


def test_regime_dialog_local_poles_and_empty_cells(app):
    import numpy as np
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from pid_tune.analysis.noise import spectra
    from pid_tune.analysis.regimes import Conditions
    from pid_tune.desktop.regimes import RegimeDialog

    n = spectra(np.arange(1000) * 1000, np.zeros(1000), 1000, [(0, 1000)])
    c = Conditions(np.zeros(7), {"eRPM[5]": np.arange(1, 8) * 9000.0}, None)
    d = RegimeDialog(None, n, c, "Roll", "°/s", None)
    d.show()
    assert not d.grab().isNull()
    assert not d.mode.model().item(1).isEnabled()
    QTest.mouseClick(d.chart, Qt.MouseButton.LeftButton, pos=d.chart.area().center())
    assert not d.open_button.isEnabled() and "no window" in d.cell.text()
    d.mode.setCurrentIndex(2)
    assert d.grid.mode == "electrical"
    d.poles.setValue(12)
    d.mode.setCurrentIndex(1)
    assert d.grid.mode == "rpm" and np.isfinite(d.grid.rotation).any()
    assert not d.grab().isNull()
    d.poles.setValue(0)
    assert d.grid.mode == "gas" and not d.mode.model().item(1).isEnabled()
    assert np.isnan(d.grid.rotation).all()
    d.close()


def test_filter_dialog_weak_signal_and_unknown_config(app):
    import numpy as np

    from pid_tune.analysis.filtering import compare
    from pid_tune.analysis.noise import spectra
    from pid_tune.desktop.filtering import FilterDialog

    x = np.zeros(2000)
    n = spectra(np.arange(len(x)) * 1000, x, 1000, [(0, len(x))])
    d = FilterDialog(None, n, compare(n, x, x), {"family": "unknown"}, 1, (0, 2000000))
    d.show()
    assert not d.overlay.isEnabled() and "Insufficient" in d.readout.text()
    for tab in range(3):
        d.tabs.setCurrentIndex(tab)
        assert not d.grab().isNull()
    d.close()


def test_chain_without_spectrum(two_flights):
    from pid_tune.desktop.chain import ChainDialog

    window, _ = two_flights
    panel = window.noise
    assert panel.chain_button.isEnabled()
    dialog = ChainDialog(panel, panel.ex.session)
    assert dialog.table.rowCount() == 9 and dialog.plot.lines
    dialog.table.setCurrentCell(7, 0)
    assert not dialog.plot.lines and "90,180" in dialog.sources.text()
    dialog.table.setCurrentCell(8, 0)
    assert dialog.plot.lines and "4000 Hz" in dialog.sources.text()
    unknown = ChainDialog(panel, dict(panel.ex.session, firmware=None))
    assert "Unknown order" in unknown.title.text()
    assert "gyro_lpf2" in unknown.findChild(widgets.QPlainTextEdit).toPlainText()


def test_trial_read_only(two_flights):
    from copy import deepcopy

    from pid_tune.desktop.chain import ChainDialog
    from pid_tune.desktop.trial import TrialDialog

    window, _ = two_flights
    session = window.explorer.session
    saved = deepcopy(session)
    chain_view = ChainDialog(window, session, window.explorer)
    chain_view.table.setCurrentCell(7, 0)
    assert not chain_view.try_button.isEnabled()
    chain_view.table.setCurrentCell(8, 0)
    assert chain_view.try_button.isEnabled()
    dialog = TrialDialog(
        chain_view, session, chain_view.result.stages[-1], window.explorer
    )
    assert "Theory alone" in dialog.status.text() and not dialog.run_button.isEnabled()
    dialog.cutoff.setValue(110)
    dialog.kind.setCurrentText("PT2")
    assert dialog.test.variant.cutoff == 110 and dialog.test.variant.kind == "PT2"
    assert not dialog.grab().isNull()
    dialog.high.setValue(60)
    assert not dialog.plot.lines and dialog.test is None
    dialog.reset.click()
    assert dialog.test.reference == dialog.test.variant
    assert len(dialog.plot.lines) == 2
    assert session == saved


def test_trial_arrow_replay(app, tmp_path):
    from types import SimpleNamespace

    import numpy as np
    import pyarrow as pa

    from pid_tune.analysis.chain import chain
    from pid_tune.analysis.explorer import Traces
    from pid_tune.analysis.navigation import Selection
    from pid_tune.blackbox.settings import resolve
    from pid_tune.desktop.trial import TrialDialog
    from pid_tune.storage.arrow import write_batches

    time = np.arange(8000) * 250
    batch = pa.record_batch(
        {"time": time, "gyroADC[0]": np.sin(2 * np.pi * 200 * time / 1e6)}
    )
    write_batches([batch], tmp_path / "test.arrow", lambda b: b)
    headers = {
        "looptime": "125",
        "pid_process_denom": "2",
        "dterm_notch_hz": "0",
        "dterm_lpf1_dyn_hz": "0,0",
        "dterm_lpf1_type": "0",
        "dterm_lpf1_static_hz": "120",
        "dterm_lpf2_type": "0",
        "dterm_lpf2_static_hz": "180",
    }
    s = {
        "file": "synthetic",
        "index": 1,
        "sha256": "a" * 64,
        "offset": 0,
        "arrow": "test.arrow",
        "interruptions": [],
        "parameters": resolve(headers, "2025.12.x"),
        "family": "2025.12.x",
        "firmware": "Betaflight 2025.12.0-beta (9d3558c3f) FC",
        "nominal_hz": 4000,
        "measured_hz": 4000,
        "capabilities": {"clock_valid": True, "conversions": {}},
        "fields": {"gyroADC[0]": {"unit": "deg/s"}},
        "frames": len(time),
    }
    traces = Traces(tmp_path / s["arrow"], s, ["gyroADC[0]"])
    ref = Selection(0, int(time[-1]) + 1, (), 0, "Filtering", ("gyroADC[0]",)).encode(
        traces
    )
    ex = SimpleNamespace(
        cache=tmp_path,
        reference=lambda: ref,
        axis=SimpleNamespace(currentIndex=lambda: 0),
    )
    dialog = TrialDialog(None, s, chain(s).stages[-2], ex)
    dialog.cutoff.setValue(160)
    assert dialog.run_button.isEnabled()
    dialog.run_button.click()
    assert dialog.worker.wait(5000)
    app.processEvents()
    assert "D before gain" in dialog.status.text()
    assert dialog.worker is None


def test_partial_response_regions(two_flights):
    from dataclasses import replace

    import numpy as np

    from pid_tune.analysis.response import reconstruct, welch
    from pid_tune.desktop.response import ResponseDialog

    window, flights = two_flights
    panel = window.pid
    window.tabs.setCurrentWidget(panel)
    run_tracking(panel)
    initial = panel.result
    assert "tracking 3/3" in panel.status.text() and "Wiener 0/3" in panel.status.text()
    x = np.random.default_rng(91).standard_normal(32768)
    s = welch(np.arange(len(x)) * 500, x, x, np.ones(len(x) - 1, bool), 2000)
    reasons = s.reasons.copy()
    reasons[2:4] = "unstable"
    reasons[5:] = "weak_input"
    mask = reasons == ""
    s = replace(
        s,
        accepted=mask,
        reasons=reasons,
        coherence=np.where(mask, s.coherence, np.nan),
        transfer=np.where(mask, s.transfer, np.nan),
    )
    axis = replace(initial.axes[0], response=reconstruct(s))
    dialog = ResponseDialog(panel, replace(initial, axes=(axis, *initial.axes[1:])))
    assert "Measured tracking" in dialog.direct.text()
    assert (
        "Partial Welch" in dialog.coverage.text()
        and "3.91 Hz" in dialog.coverage.text()
    )
    assert "Wiener" in dialog.info.text() and not dialog.step.lines
    assert dialog.regions.count() == 4 and "Bin at" in dialog.regions.itemText(2)
    assert (
        dialog.table.item(2, 4).text() == "1.0000"
        and dialog.table.item(2, 2).text() == "—"
    )
    dialog.regions.setCurrentIndex(1)
    dialog.inspect.click()
    assert dialog.tabs.currentWidget() == dialog.table
    selection = dialog.table.selectedRanges()[0]
    assert (selection.topRow(), selection.bottomRow()) == (2, 3)
    dialog.regions.setCurrentIndex(2)
    dialog.inspect.click()
    assert dialog.table.currentRow() == 4
    dialog.axis.setCurrentIndex(1)
    assert (
        dialog.table.item(0, 4).text() == "—" and dialog.table.item(0, 1).text() == "—"
    )
    dialog.close()
    wait_import(window, [flights[1]])
    run_tracking(panel)
    assert panel.response.isEnabled()
    missing = ResponseDialog(panel, panel.result)
    assert "setpoint[0]" in missing.direct.text()
    assert not missing.inspect.isEnabled() and not missing.open_button.isEnabled()


def check_maneuver_navigation(ex):
    from pid_tune.analysis.tracking import tracking
    from pid_tune.desktop.maneuvers import ManeuverDialog
    from pid_tune.desktop.tracking import LABELS

    ex.plot.reset()
    result = tracking(ex.cache, ex.session, ex.reference())
    d = ManeuverDialog(ex, result, LABELS)
    d.show()
    assert len(d.items) == 6 and len(d.result.groups) == 6
    assert d.plot.lines and not d.grab().isNull()
    d.tabs.setCurrentIndex(1)
    assert d.freq.rowCount() == 20
    d.exclude.click()
    assert len(d.result.groups) == 5 and len(result.axes[0].maneuvers) == 13
    d.reset.click()
    assert len(d.result.groups) == 6
    d.gas.setCurrentIndex(3)
    assert not d.items and not d.open_button.isEnabled() and not d.freq.rowCount()
    d.gas.setCurrentIndex(0)
    d.kind.setCurrentIndex(1)
    assert len(d.items) == 7 and d.items[0].rebound is not None
    d.axis.setCurrentIndex(2)
    d.events.setCurrentCell(1, 0)
    e = d.items[1]
    d.open_button.click()
    assert d.target == (2, e.first, e.stop)
    d.close()


def check_chirp_navigation(ex, app):
    from pid_tune.desktop.chirp import ChirpDialog
    from pid_tune.desktop.tracking import LABELS

    d = ChirpDialog(ex, ex, LABELS)
    d.show()
    assert d.worker.wait(10000)
    app.processEvents()
    assert len(d.results) == 6
    d.mode.setCurrentIndex(1)
    assert d.plot.plot.lines and "−3 dB" in d.plot.summary.text()
    d.tabs.setCurrentIndex(2)
    assert not d.window_button.isEnabled()
    assert d.overlay.result.blocker == "disjoint"
    d.sweeps.setCurrentCell(1, 0)
    assert d.overlay.result.median_pct == pytest.approx(16.09, abs=0.01)
    assert len(d.overlay.plot.lines) == 2 and not d.grab().isNull()
    d.overlay.mode.setCurrentIndex(1)
    assert d.overlay.grid.rowCount() == 49
    d.overlay.selection.setCurrentIndex(1)
    assert d.overlay.result.median_pct is None
    d.sweeps.setCurrentCell(0, 0)
    d.exclude.click()
    assert not d.plot.plot.lines and not d.freq.rowCount()
    assert d.overlay.result is None
    d.exclude.click()
    assert d.plot.plot.lines
    d.mode.setCurrentIndex(0)
    d.tabs.setCurrentIndex(1)
    assert d.window_button.isEnabled()
    d.window_button.click()
    axis, start, stop = d.target
    assert axis == 0 and stop - start == d.current.size
    assert d.current.first <= start < stop <= d.current.stop


def test_event_panel_empty(two_flights, app):
    window, _ = two_flights
    panel = window.events_panel
    window.tabs.setCurrentWidget(panel)
    panel.scan.click()
    assert panel.worker.wait(5000)
    app.processEvents()
    assert panel.result.status in ("empty", "excluded")
    assert not panel.jump.isEnabled()


def check_event_navigation(ex, app):
    from pid_tune.desktop.events import EventsPanel

    panel = EventsPanel(ex)
    panel.show()
    panel.scan.click()
    assert panel.worker.wait(5000)
    app.processEvents()
    assert len(panel.rows) == 64
    panel.kind.setCurrentIndex(1)
    assert len(panel.rows) == 16
    panel.next.click()
    e = panel.rows[1]
    assert panel.grid.currentRow() == 1
    assert not panel.grab().isNull()
    panel.jump.click()
    assert ex.plot.pins == [e.anchor]
    assert ex.plot.traces.interval(ex.plot.start, ex.plot.end) == e.view
    from pid_tune.desktop.events import NAMES, ResponseDialog

    panel.measurement.setCurrentIndex(2)
    assert panel.rows and all(not q.response.complete for q in panel.rows)
    event = panel.rows[0]
    d = ResponseDialog(panel, event, NAMES)
    assert "new directive" in d.summary.text()
    d.zoom.setCurrentIndex(1)
    assert d.plot.lines[0].x[0] == 0
    assert d.plot.lines[0].x[-1] < event.response.duration_ms
    assert not d.grab().isNull()
    d.close()
    panel.jump.click()
    assert ex.plot.pins[0] == event.anchor and len(ex.plot.pins) == 2
    assert ex.plot.traces.time[ex.plot.pins[1]] == event.at_us + round(
        event.response.duration_ms * 1000
    )
    panel.measurement.setCurrentIndex(4)
    d = ResponseDialog(panel, panel.rows[0], NAMES)
    d.grid.setCurrentCell(0, 0)
    assert d.motor.currentData() == panel.rows[0].response.contacts[0].motor
    d.close()
    panel.axis.setCurrentIndex(4)
    assert not panel.rows and not panel.jump.isEnabled()
    panel.reset()
    assert len(panel.rows) == 64
    panel.kind.setCurrentIndex(3)
    d = ResponseDialog(panel, panel.rows[0], NAMES)
    assert d.grid.rowCount() == 3 and not d.grab().isNull()
    d.close()
    panel.close()


def check_diagnostics(ex, app):
    from pid_tune.desktop.diagnostics import DiagnosticsPanel

    panel = DiagnosticsPanel(ex)
    panel.show()
    panel.scan.click()
    assert panel.worker.wait(10000)
    app.processEvents()
    assert len(panel.rows) == 14
    seen = set()
    for row, c in enumerate(panel.rows):
        panel.grid.selectRow(row)
        for i, proof in enumerate(c.proofs):
            panel.proofs.setCurrentIndex(i)
            is_stop = bool(proof.event and proof.event.kind == "stop")
            assert panel.similar.isEnabled() == is_stop
            assert panel.witness_status.text()
            seen.add(is_stop)
        panel.proofs.setCurrentIndex(0)
        panel.jump.click()
        proof = c.proofs[0]
        assert ex.plot.pins == [proof.anchor]
        assert ex.plot.traces.interval(ex.plot.start, ex.plot.end) == (
            proof.first,
            proof.stop,
        )
        QTimer.singleShot(5, lambda: app.activeModalWidget().reject())
        panel.inspect()
    assert seen == {False, True}
    panel.filters["family"].setCurrentIndex(1)
    assert len(panel.rows) == 3
    card = panel.card
    panel.note.setText("À revoir")
    panel.save.click()
    panel.toggle.click()
    assert card not in panel.rows
    panel.hidden.setChecked(True)
    panel.grid.selectRow(panel.rows.index(card))
    assert panel.note.text() == "À revoir"
    assert panel.toggle.text() == "Replay"
    panel.toggle.click()
    panel.hidden.setChecked(False)
    assert card in panel.rows
    panel.bind()
    assert not panel.rows and not panel.jump.isEnabled()
    panel.close()


def check_event_reviews(ex, app):
    from dataclasses import replace

    from pid_tune.desktop.diagnostics import DiagnosticsPanel
    from pid_tune.desktop.events import EventsPanel

    panel = EventsPanel(ex)
    diagnostics = DiagnosticsPanel(ex)
    panel.reviewed.connect(diagnostics.invalidate)
    for view in (panel, diagnostics):
        view.scan.click()
        assert view.worker.wait(10000)
        app.processEvents()
    card = diagnostics.rows[0]
    event = card.proofs[0].event
    row = next(
        i
        for i, e in enumerate(panel.rows)
        if e.anchor == event.anchor and e.axis == event.axis
    )
    panel.grid.setCurrentCell(row, 0)

    def edit():
        d = app.activeModalWidget()
        d.decision.setCurrentIndex(d.decision.findData("excluded"))
        d.note.setPlainText("Passage à vérifier")
        d.submit.click()

    QTimer.singleShot(10, edit)
    panel.edit.click()
    assert diagnostics.worker.wait(10000)
    app.processEvents()
    changed = next(c for c in diagnostics.rows if c.key == card.key)
    assert (changed.count, changed.eligible) == (card.count - 1, card.eligible - 1)
    panel.reviewed.disconnect(diagnostics.invalidate)
    panel.bind()
    panel.scan.click()
    assert panel.worker.wait(10000)
    app.processEvents()
    panel.review_filter.setCurrentIndex(panel.review_filter.findData("excluded"))
    assert len(panel.rows) == 1 and "Passage à vérifier" in panel.detail.text()
    panel.result = replace(panel.result, method="next")
    panel.reload_reviews()
    assert len(panel.orphans) == 1 and not panel.rows
    panel.result = replace(panel.result, method=next(iter(panel.orphans)).method)
    panel.reload_reviews()

    panel.reviewed.connect(diagnostics.invalidate)

    def restore():
        d = app.activeModalWidget()
        d.versions.setCurrentIndex(1)
        d.submit.click()

    QTimer.singleShot(10, restore)
    panel.edit.click()
    assert diagnostics.worker.wait(10000)
    app.processEvents()
    assert not panel.rows and diagnostics.rows[0].count == card.count
    panel.close()
    diagnostics.close()


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
def test_witness_sessions_and_anchor(tmp_path, app, monkeypatch):
    from contextlib import closing

    from pid_tune.analysis.witnesses import load
    from pid_tune.desktop.paired_stops import PairDialog
    from pid_tune.desktop.witnesses import DistanceDialog, WitnessDialog
    from pid_tune.importer import Library

    w = Window(tmp_path)
    w.show()
    w.welcome.hide()
    w.split.show()
    root = Path(__file__).resolve().parents[1] / "data/blackbox/chirp"
    with closing(Library(tmp_path)) as lib:
        for file in ("20250907_aosmini_00.bbl", "20250918_aosmini_00.bbl", "8.bbl"):
            r = lib.import_file(root / file)
            s = dict(r["sessions"][0], file=file, sha256=r["sha256"])
            w.entries.append(s)
            w.sessions.addItem(file)
    assert load(tmp_path, w.entries[-1]).reason == "no_stops"
    w.sessions.setCurrentRow(0)
    v = w.events_panel
    w.tabs.setCurrentWidget(v)
    v.scan.click()
    assert v.worker.wait(10000)
    app.processEvents()
    v.grid.selectRow(next(i for i, e in enumerate(v.rows) if e.anchor == 396786))
    assert v.similar.isEnabled()

    diagnostics = w.diagnostics
    w.tabs.setCurrentWidget(diagnostics)
    diagnostics.scan.click()
    assert diagnostics.worker.wait(15000)
    app.processEvents()
    for row, card in enumerate(diagnostics.rows):
        diagnostics.grid.selectRow(row)
        for index, proof in enumerate(card.proofs):
            diagnostics.proofs.setCurrentIndex(index)
            if "closest match" in diagnostics.witness_status.text():
                break
        else:
            continue
        break
    else:
        pytest.fail("No local reference found")
    before = diagnostics.witness_status.text()

    def inspect_proof(d):
        assert d.event is proof.event
        assert d.worker.wait(10000)
        app.processEvents()
        assert d.rows
        candidate = d.rows[0].candidate
        d.grid.selectRow(0)
        d.exclude.click()
        assert diagnostics.witness_status.text() != before
        d.rejected.setChecked(True)
        d.grid.selectRow(
            next(i for i, c in enumerate(d.rows) if c.candidate == candidate)
        )
        d.exclude.click()
        assert diagnostics.witness_status.text() == before
        d.close()
        return 0

    monkeypatch.setattr(WitnessDialog, "exec", inspect_proof)
    diagnostics.find_similar()
    w.tabs.setCurrentWidget(v)

    def inspect(d):
        def wait():
            assert d.worker.wait(10000)
            app.processEvents()
            assert d.worker is None

        wait()
        assert len(d.rows) == 1
        d.sessions.item(0).setSelected(True)
        wait()
        assert len(d.rows) == 1
        d.rejected.setChecked(True)
        assert sum("machine" in c.refusals for c in d.rows) == 13
        d.rejected.setChecked(False)
        d.confirm.setChecked(True)
        d.strict.setChecked(True)
        assert len(d.rows) == 3
        d.grid.selectRow(
            next(
                i for i, c in enumerate(d.rows) if c.candidate.identity.anchor == 78559
            )
        )
        assert "Capped" in d.detail.text()
        from pid_tune.desktop.configuration import ConfigurationDialog

        def verify_settings(dialog):
            assert [r.key for r in dialog.visible_rows] == [
                "measured_hz",
                "rc_smoothing_active_cutoffs_ff_sp_thr.setpoint",
                "rc_smoothing_active_cutoffs_ff_sp_thr.throttle",
            ]
            assert all(r.group == "session" for r in dialog.visible_rows)
            dialog.close()

        with monkeypatch.context() as patch:
            patch.setattr(ConfigurationDialog, "exec", verify_settings)
            d.show_settings()
        assert [c.candidate.identity.anchor for c in d.rows] == [540200, 78559, 437103]
        assert d.explain.isEnabled() and "excluded" in d.detail.text()
        details = DistanceDialog(d, d.origin, d.ranking.visible[1])
        assert details.grid.rowCount() == 8
        assert details.grid.item(7, 3).text() == "Excluded"
        assert len(details.plot.lines) == 2
        assert not details.grab().isNull()
        details.close()
        d.compare_selected()
        d.exclude.click()
        assert len(d.rows) == 2
        d.rejected.setChecked(True)
        d.grid.selectRow(
            next(
                i for i, c in enumerate(d.rows) if c.candidate.identity.anchor == 78559
            )
        )
        assert not d.compare_button.isEnabled()
        d.exclude.click()
        d.grid.selectRow(
            next(
                i
                for i, c in enumerate(d.rows)
                if "axis" in c.refusals
                and d.rows[i].candidate.source != d.origin.source
            )
        )
        assert d.compare_button.isEnabled()
        d.compare_selected()
        d.rejected.setChecked(False)
        assert len(d.rows) == 3
        d.grid.selectRow(1)
        d.open_stop()
        return d.result()

    def check_pair(dialog):
        assert dialog.worker.wait(10000)
        app.processEvents()
        assert dialog.pair is not None
        if dialog.pair.refusals:
            assert "Different conditions" in dialog.info.text()
            assert not any(m.delta is not None for m in dialog.pair.metrics)
        else:
            assert dialog.pair.a.response.duration_ms == 250
            assert dialog.grid.item(7, 4).text() == "-10.548"
            assert len(dialog.plots[0].lines) == 3
            dialog.overlay.click()
            dialog.zoom.click()
            dialog.swap.click()
            assert dialog.grid.item(7, 4).text() == "+10.548"
            assert len(dialog.plots[0].lines) == 6 and dialog.plots[1].isHidden()
            assert not dialog.grab().isNull()
        dialog.close()

    monkeypatch.setattr(PairDialog, "exec", check_pair)
    monkeypatch.setattr(WitnessDialog, "exec", inspect)
    v.find_similar()
    assert w.sessions.currentRow() == 1
    assert w.explorer.plot.pins == [78559]
    assert w.tabs.currentWidget() is w.explorer
    w.close()


def check_advisor(ex, app):
    from copy import deepcopy

    from pid_tune.desktop.advisor import AdvisorDialog
    from pid_tune.desktop.diagnostics import DiagnosticsPanel
    from pid_tune.storage.annotations import exclude_pair

    panel = DiagnosticsPanel(ex)
    d = AdvisorDialog(panel)
    d.show()

    def wait():
        assert d.worker.wait(20000)
        app.processEvents()
        assert len(d.rows) == 22

    wait()

    def select(axis):
        row = next(
            i
            for i, c in enumerate(d.rows)
            if c["rule_id"] == "pid.stop" and c["scope"]["axis"] == axis
        )
        d.grid.selectRow(row)
        return d.rows[row]

    select("yaw")
    assert (
        not d.compare.isEnabled()
        and "No comparable response" in d.witnesses.currentText()
    )
    c = select("roll")
    assert d.sources.count() == 8 and d.witnesses.count() == 3
    assert d.compare.isEnabled()
    before = deepcopy(d.report)
    d.toggle.click()
    assert len(d.rows) == 21 and d.report == before
    d.hidden.click()
    select("roll")
    d.toggle.click()
    assert d.report == before
    d.witnesses.setCurrentIndex(
        next(i for i in range(3) if "Counter-example" in d.witnesses.itemText(i))
    )
    a, b = d.pair()
    assert not d.grab().isNull()
    d.exclude.click()
    assert d.report is None and not d.open_source.isEnabled()
    wait()
    assert d.witnesses.count() == 2
    changed = select("roll")
    assert changed["revision"] != c["revision"] and changed["count"] == c["count"]
    assert d.report["evidence"] == before["evidence"]
    assert all(
        d.report["passages"][w["passage_id"]]["anchor"] != b.identity.anchor
        for w in d.origin["witnesses"]
    )
    exclude_pair(ex.cache, a, b, False)
    _, other = d.pair()
    d.open_witness.click()
    ex.restore(d.target)
    assert ex.plot.pins == [other.identity.anchor]
    panel.close()


def test_profile_library(tmp_path, app):
    from PySide6.QtGui import QImage

    from pid_tune.desktop.profiles import Editor, ProfilesDialog, photo_bytes
    from pid_tune.storage import profiles

    image = QImage(800, 400, QImage.Format.Format_RGB32)
    image.fill(0xFF4488CC)
    image.setText("Comment", "private")
    path = str(tmp_path / "photo.png")
    assert image.save(path)
    photo = photo_bytes(path)
    clean = QImage.fromData(photo)
    assert clean.width() == 512 and clean.height() == 256 and not clean.textKeys()
    s = {
        "sha256": "a" * 64,
        "offset": 10,
        "index": 1,
        "frames": 5,
        "craft": "AOS",
        "board": "FC",
        "file": "test.bbl",
        "firmware": "BF 2025",
        "start_datetime": "2025-01-02",
        "parameters": {"motor_poles": {"value": 12, "raw": "12"}},
    }
    profiles.register(tmp_path, [s])
    panel = ProfilesDialog(None, tmp_path, s)
    editor = Editor(panel, None, panel.flight)
    editor.fields["poles"].setText("13")
    editor.accept()
    assert editor.error.text() and not editor.result()
    editor.fields["poles"].setText("14")
    editor.fields["size_in"].setText("3,5")
    editor.accept()
    assert editor.hardware.size_in == 3.5
    p = profiles.save(tmp_path, editor.hardware, photo)
    panel.reload(p.uid)
    panel.show()
    assert "Compatible" in panel.info.text() and panel.flight.uid is None
    panel.link.click()
    assert panel.flight.uid == p.uid and "conflicting" in panel.info.text()
    panel.poles.setText("16")
    panel.apply.click()
    assert profiles.session_poles(tmp_path, s) == (16, "correction")
    panel.archive.click()
    assert panel.archive.text() == "Restore" and not panel.link.isEnabled()
    panel.archive.click()
    panel.only.click()
    for box, q in zip(panel.filters, ("BF", "2025", "motor_poles=12"), strict=True):
        box.setText(q)
    assert panel.grid.rowCount() == 1 and not panel.grab().isNull()
    panel.unlink.click()
    assert panel.grid.rowCount() == 0
    panel.only.click()
    assert panel.flight.uid is None
    panel.close()


def test_configuration_dialog(app, tmp_path, monkeypatch):
    from pid_tune.blackbox.settings import resolve
    from pid_tune.desktop.configuration import ConfigurationDialog
    from pid_tune.desktop.profiles import ProfilesDialog
    from pid_tune.storage import profiles

    a = {
        "sha256": "a" * 64,
        "offset": 0,
        "index": 1,
        "frames": 3,
        "file": "test.bbl",
        "family": "3.1.x",
        "parameters": resolve({"dynThrPID": "15"}, "3.1.x"),
    }
    b = dict(
        a,
        offset=1000,
        index=2,
        family="2025.12.x",
        parameters=resolve({"tpa_rate": "35"}, "2025.12.x"),
    )
    profiles.register(tmp_path, [a, b])
    for f in profiles.library(tmp_path)[1]:
        profiles.associate(
            tmp_path, f, profiles.save(tmp_path, profiles.Hardware("AOS"))
        )
    panel = ProfilesDialog(None, tmp_path, a)

    def inspect(dialog):
        assert "Separate drones" in dialog.warning.text()
        dialog.search.setText("dynThrPID")
        assert dialog.grid.rowCount() == 1 and dialog.grid.item(0, 5).text() == "+20"
        assert "dynThrPID" in dialog.detail.text()
        dialog.swap.click()
        assert dialog.grid.item(0, 5).text() == "-20"
        dialog.search.clear()
        dialog.mode.setCurrentIndex(2)
        assert dialog.grid.rowCount() > 0
        dialog.a.setCurrentIndex(dialog.b.currentIndex())
        assert not dialog.grid.rowCount() and "Same session" in dialog.warning.text()
        dialog.close()

    monkeypatch.setattr(ConfigurationDialog, "exec", inspect)
    panel.compare_settings()
    panel.close()


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
def test_multiflight_gestures_and_targeted_rpm(tmp_path, app, monkeypatch):
    from contextlib import closing

    from pid_tune.desktop.multiflight import MultiDialog
    from pid_tune.desktop.profiles import ProfilesDialog
    from pid_tune.desktop.witnesses import WitnessDialog
    from pid_tune.importer import Library
    from pid_tune.storage import profiles

    w = Window(tmp_path)
    w.show()
    w.welcome.hide()
    w.split.show()
    root = Path(__file__).resolve().parents[1] / "data/blackbox/chirp"
    with closing(Library(tmp_path)) as lib:
        for file in ("20250907_aosmini_00.bbl", "20250918_aosmini_00.bbl"):
            r = lib.import_file(root / file)
            w.entries.append(dict(r["sessions"][0], file=file, sha256=r["sha256"]))
            w.sessions.addItem(file)
    profiles.register(tmp_path, w.entries)
    w.sessions.setCurrentRow(0)
    diag = w.diagnostics
    diag.start()
    assert diag.worker.wait(20000)
    app.processEvents()
    report = diag.result
    pool = diag.pool

    def correct(d):
        d.poles.setText("14")
        d.apply.click()
        d.close()

    monkeypatch.setattr(ProfilesDialog, "exec", correct)
    w.open_profiles()
    assert diag.worker.wait(10000)
    app.processEvents()
    assert w.entries[0]["parameters"]["motor_poles"]["value"] == 12
    assert w.explorer.rpm_session["rpm_poles"] == 14
    for axis, old in report.spectra.items():
        new = diag.result.spectra[axis]
        assert old.conditions.poles == 12 and new.conditions.poles == 14
        assert new.windows is old.windows and new.pair is old.pair
        assert new.conditions.electrical is old.conditions.electrical
    for card in report.cards:
        if card.family != "mechanical" or card.regime != "rpm":
            assert any(c is card for c in diag.result.cards)

    def source_stop(p):
        return next(s for s in p.stops if s.identity.anchor == 396786)

    a = source_stop(pool)
    b = source_stop(diag.pool)
    assert b.inputs.series is a.inputs.series
    assert b.inputs.motor_hz == pytest.approx(a.inputs.motor_hz * 12 / 14)
    assert profiles.session_poles(tmp_path, w.entries[1]) == (12, "log")

    profiles_a, profiles_b = [
        profiles.save(tmp_path, profiles.Hardware("AOS")) for _ in range(2)
    ]
    first, second = profiles.live_flights(tmp_path, w.entries)
    profiles.associate(tmp_path, first, profiles_a)
    profiles.associate(tmp_path, second, profiles_b)

    def inspect(d):
        assert d.worker.wait(20000)
        app.processEvents()
        assert d.origins.count() == 1 and d.origin.identity.anchor == 396786
        assert d.origin.inputs.motor_hz == b.inputs.motor_hz
        d.confirm.setChecked(True)
        d.rejected.setChecked(True)
        assert len(d.rows) == 1 and "machine" in d.rows[0].refusals
        assert not d.compare_button.isEnabled()
        profiles.associate(
            tmp_path, profiles.live_flights(tmp_path, w.entries)[1], profiles_a
        )
        d.confirm.setChecked(False)
        d.rejected.setChecked(False)
        d.strict.setChecked(True)
        assert len(d.rows) == 1 and d.rows[0].candidate.identity.anchor == 78559
        d.open_stop()
        return d.result()

    def compare(d):
        for (start, end), t in zip(d.ranges, [198.157899, 39.239838], strict=True):
            start.setValue(t)
            end.setValue(t + 0.000001)
        d.show_gestures()

    monkeypatch.setattr(MultiDialog, "exec", compare)
    monkeypatch.setattr(WitnessDialog, "exec", inspect)
    w.compare_flights()
    assert w.sessions.currentRow() == 1 and w.explorer.plot.pins == [78559]
    w.close()


def test_dashboard_ignores_late_results(two_flights, app, monkeypatch):
    from threading import Event

    from pid_tune.analysis.events import Timeline
    from pid_tune.desktop import dashboard

    w, _ = two_flights
    s = w.entries[0]
    s["free_flight_ranges"] = [[0, s["frames"]]]
    s["capabilities"]["clock_valid"] = True
    w.entries.append(dict(s, offset=1, index=2, craft="B"))
    w.sessions.addItem("B")
    started = Event()
    release = Event()
    calls = []

    def delayed(cache, session, cancelled, publish):
        calls.append(session["index"])
        started.set()
        release.wait(5)
        publish("events", (Timeline((), (), "empty"), []))
        return {"cards": [], "profile": "test"}, {}

    monkeypatch.setattr(dashboard, "inspect_session", delayed)
    panel = w.dashboard
    w.tabs.setCurrentWidget(w.summary)
    panel.invalidate()
    panel.start()
    try:
        assert started.wait(3)
        old = panel.generation
        w.sessions.setCurrentRow(1)
        panel.receive(old, "tracking", object())
        assert not panel.results and "Session 2" in panel.status.text()
        assert "Waiting" in panel.grid.item(0, 1).text()
    finally:
        release.set()
    assert panel.worker.wait(5000)
    app.processEvents()
    panel.start()
    assert panel.worker.wait(5000)
    app.processEvents()
    assert calls == [1, 2] and set(panel.results) == {"events", "advisor"}
    assert panel.grid.item(2, 1).text() == "No stop"
    panel.invalidate()
    panel.run.click()
    assert not panel.pending and "canceled" in panel.status.text()
    w.entries[0]["free_flight_ranges"] = []
    w.sessions.setCurrentRow(0)
    assert not panel.run.isEnabled() and "No free Acro range" in panel.status.text()
    assert not panel.results and not panel.grid.item(0, 1).text().startswith("Pending")


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
def test_dashboard_proofs_and_return(tmp_path, app, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from pid_tune.desktop.advisor import AdvisorDialog

    w = Window(tmp_path)
    w.show()
    log = (
        Path(__file__).resolve().parents[1]
        / "data/blackbox/chirp/20250907_aosmini_00.bbl"
    )
    wait_import(w, [log])
    d = w.dashboard
    d.start()
    assert d.worker.wait(30000)
    app.processEvents()
    assert list(d.results) == ["events", "diagnostics", "tracking", "advisor"]
    assert d.grid.item(5, 1).text() == "33 / 52 / 26"
    assert d.grid.item(2, 1).text() == "8 · 3 rebounds"
    assert "64 maneuvers" in d.info.text()
    d.open(5, 1)
    assert w.raw_settings.item(w.raw_settings.currentRow(), 0).text() == "rollPID"
    QTest.keyClick(w, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
    assert w.tabs.currentWidget() is w.summary
    d.open(0, 2)
    assert w.pid.result is d.results["tracking"] and w.pid.table.currentRow() == 1
    assert (
        w.explorer.axis.currentIndex() == 1 and "gyroADC[1]" in w.explorer.selection()
    )
    w.tabs.setCurrentWidget(w.summary)
    before = d.grid.item(1, 1).text()
    d.band.setCurrentIndex(1)
    assert d.grid.item(1, 1).text() != before and not d.worker
    d.open(1, 1)
    spec = d.results["diagnostics"][0].spectra["roll"]
    assert w.noise.result is spec.windows and w.noise.high.value() == 90
    assert "Free Acro" in w.noise.summary.text()
    w.tabs.setCurrentWidget(w.summary)
    d.open(2, 1)
    events = w.events_panel
    assert events.result is d.results["events"][0]
    assert events.rows[events.grid.currentRow()].response.rebound
    events.grid.selectRow(0)
    QTest.keyClick(w, Qt.Key.Key_F3)
    assert events.grid.currentRow() == 1
    assert "Event · Roll" in w.context.text()
    QTest.keyClick(w, Qt.Key.Key_F3, Qt.KeyboardModifier.ShiftModifier)
    assert events.grid.currentRow() == 0
    assert not w.steps[0].isEnabled()
    w.tabs.setCurrentWidget(w.summary)
    d.open(3, 1)
    assert w.diagnostics.result is d.results["diagnostics"][0]
    assert w.diagnostics.card.axis == "roll"
    w.tabs.setCurrentWidget(w.summary)
    seen = []

    def inspect(dialog):
        assert dialog.worker is None
        seen.append(dialog.rows[dialog.grid.currentRow()])
        dialog.close()
        return 0

    monkeypatch.setattr(AdvisorDialog, "exec", inspect)
    d.open(4, 1)
    assert seen == [d.actions[4, 1][1]]
    assert seen[0]["scope"]["axis"] == "roll"
    from pid_tune.advisor.plan import identity
    from pid_tune.desktop.trial import TrialDialog

    dialog = AdvisorDialog(w.diagnostics, d.results["advisor"])
    dialog.show()
    assert dialog.pages.currentWidget() is dialog.overview
    assert dialog.priorities.rowCount() == 22
    assert "No qualified range" in dialog.verdict.text()
    assert not dialog.gains.verify.isEnabled()
    tuning = dialog.advanced
    dialog.pages.setCurrentWidget(tuning)
    assert len(tuning.rows) == 15 and tuning.proofs.count() == 2
    assert "0/14" in tuning.note.text() and tuning.hint is None
    assert tuning.gas.value() == 70
    tuning.target.setValue(30)
    tuning.tolerance.setValue(1)
    assert "58–62" in tuning.simulation.text()
    tuning.grid.selectRow(11)
    assert tuning.row is None and tuning.model.isHidden()
    assert tuning.rows[11]["target_rpm"] == 2500
    assert tuning.open.isEnabled() and tuning.proofs.currentData()
    dialog.pages.setCurrentWidget(dialog.gains)
    assert dialog.gains.grid.rowCount() == 15
    assert dialog.gains.grid.item(0, 2).text() == "33"
    assert dialog.gains.grid.item(4, 2).text() == "0"
    assert dialog.gains.proofs.count() > 0
    assert dialog.gains.check.isEnabled()
    dialog.gains.check.click()
    assert dialog.pages.currentIndex() == 1
    assert dialog.primary == identity(seen[0]) == "notches.rpm/roll"
    dialog.toggle.click()
    dialog.follow("pid.stop/roll")
    assert "Blocked" in dialog.detail.toPlainText()
    assert "D power" in dialog.detail.toPlainText()
    assert dialog.blockers.isEnabled()
    dialog.dependencies.actions()[0].trigger()
    assert dialog.hidden.isChecked()
    assert identity(dialog.rows[dialog.grid.currentRow()]) == "notches.rpm/roll"
    dialog.toggle.click()
    dialog.follow("filters.gyro/pitch")
    trials = []

    def examine(trial):
        trials.append((trial.axis.currentIndex(), trial.reference, trial.stage.key))
        return 0

    monkeypatch.setattr(TrialDialog, "exec", examine)
    dialog.trial.click()
    assert trials == [(1, dialog.sources.currentData(), "gyro_lpf2")]
    panel = dialog.filter_panel
    dialog.pages.setCurrentWidget(panel)
    assert panel.grid.rowCount() == 4 and panel.tracks.rowCount() >= 6
    assert panel.jump.isEnabled() and "gyroUnfilt" in panel.info.text()
    panel.grid.selectRow(3)
    assert panel.cutoff.value() == 120 and panel.cutoff.minimum() == 115
    assert "115–117 Hz" in panel.detail.text()
    panel.cutoff.setValue(118)
    assert "D LPF 2" in panel.info.text()

    def check_variant(trial):
        assert trial.test.variant.cutoff == 118 and trial.test.reference.cutoff == 120
        assert trial.reference and not trial.run_button.isEnabled()
        trials.append("D")
        return 0

    monkeypatch.setattr(TrialDialog, "exec", check_variant)
    panel.trial.click()
    assert trials[-1] == "D"
    panel.objective.setCurrentIndex(1)
    assert panel.cutoff.maximum() < 120 and panel.trial.isEnabled()
    assert "115–117 Hz" not in panel.detail.text()
    panel.delay.setValue(0)
    assert not panel.trial.isEnabled()
    panel.objective.setCurrentIndex(2)
    assert panel.cutoff.minimum() > 120 and panel.trial.isEnabled()
    panel.objective.setCurrentIndex(0)
    assert panel.cutoff.minimum() == 120
    assert "115–117 Hz" not in panel.detail.text()
    panel.grid.selectRow(0)
    assert not panel.trial.isEnabled()
    dialog.filters[4].setCurrentIndex(dialog.filters[4].findData("blocked"))
    assert dialog.rows and all(
        dialog.plan["checks"][identity(c)]["status"] == "blocked" for c in dialog.rows
    )
    dialog.first.click()
    assert dialog.grid.currentRow() == 0
    dialog.close()
    w.tabs.setCurrentWidget(w.explorer)
    w.explorer.axis.setCurrentIndex(0)
    w.explorer.show_frames(405000, 487000)

    def scope(dialog):
        assert dialog.worker.wait(15000)
        app.processEvents()
        assert dialog.report["frames"] == (405000, 487000)
        assert len(dialog.rows) == 7
        assert dialog.gains.grid.rowCount() == 5
        assert all(r["axis"] in (None, "roll") for r in dialog.advanced.rows)
        assert all(
            405000 <= p["anchor"] < 487000 for p in dialog.report["passages"].values()
        )
        dialog.follow("pid.stop/roll")
        assert not dialog.check.isEnabled()
        dialog.objective.setCurrentIndex(1)
        assert dialog.worker.wait(15000)
        app.processEvents()
        assert dialog.report["objective"] == "preserve"
        dialog.close()
        return 0

    monkeypatch.setattr(AdvisorDialog, "exec", scope)
    w.routes[6].trigger()
    w.close()


def test_navigation_history_and_restart(two_flights, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    w, flights = two_flights
    alt = Qt.KeyboardModifier.AltModifier
    ex = w.explorer
    ex.plot.pins = [6, 12]
    before = ex.reference()
    assert "Session 1" in w.context.text()
    assert "Roll" in w.context.text()
    assert "µs" in ex.begin.toolTip()
    assert ex.begin.value() == pytest.approx(
        (ex.plot.start - ex.session["first_us"]) / 1e6
    )
    assert ex.span.suffix() == " ms"
    w.activateWindow()
    app.processEvents()
    QTest.keyClick(w, Qt.Key.Key_5, alt)
    assert w.tabs.currentWidget() is w.events_panel
    w.events_panel.axis.setCurrentIndex(1)
    QTest.keyClick(w, Qt.Key.Key_6, alt)
    assert w.tabs.currentWidget() is w.diagnostics
    ex.plot.reset()
    QTest.keyClick(w, Qt.Key.Key_Left, alt)
    assert w.tabs.currentWidget() is w.events_panel
    assert w.events_panel.axis.currentIndex() == 1
    QTest.keyClick(w, Qt.Key.Key_Left, alt)
    assert w.tabs.currentWidget() is ex and ex.reference() == before
    w.close()
    reopened = Window(w.cache)
    reopened.show()
    wait_import(reopened, flights)
    reopened.tabs.setCurrentWidget(reopened.explorer)
    assert reopened.explorer.reference() == before
    assert reopened.routes[7].isEnabled()
    for i in range(10):
        reopened.sessions.setCurrentRow((i + 1) % 2)
        assert not reopened.back.isEnabled()
        assert reopened.explorer.session is reopened.entries[(i + 1) % 2]
    assert reopened.explorer.reference() == before
    reopened.close()


def test_empty_routes_and_cancel_feedback(tmp_path, app):
    w = Window(tmp_path)
    w.show()
    assert not any(action.isEnabled() for action in w.routes[:8])
    assert w.routes[8].isEnabled() and not w.context.isVisible()
    w.load([tmp_path / "absent.bbl"])
    assert not w.routes[8].isEnabled()
    w.cancel()
    assert not w.stop.isEnabled() and "Cancellation" in w.status.text()
    assert w.worker.wait(5000)
    app.processEvents()
    assert w.worker is None and not w.preview.isVisible()
    assert not w.back.isEnabled() and not w.context.isVisible()
    w.close()


def test_navigation_contrast(app, tmp_path):
    from PySide6.QtGui import QPalette

    def luminance(color):
        channels = color.getRgbF()[:3]
        return sum(
            weight * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
            for weight, v in zip((0.2126, 0.7152, 0.0722), channels, strict=True)
        )

    w = Window(tmp_path)
    w.show()
    for widget, foreground, background in (
        (w.status, "WindowText", "Window"),
        (w.open_button, "ButtonText", "Button"),
        (w.raw_settings, "HighlightedText", "Highlight"),
        (w.compare, "ButtonText", "Button"),
    ):
        widget.ensurePolished()
        group = (
            QPalette.ColorGroup.Active
            if widget.isEnabled()
            else QPalette.ColorGroup.Disabled
        )
        low, high = sorted(
            luminance(widget.palette().color(group, QPalette.ColorRole[name]))
            for name in (foreground, background)
        )
        assert (high + 0.05) / (low + 0.05) >= 4.5, widget
    w.close()


def test_offline_guide_examples_and_shortcut(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from pid_tune.desktop import guide

    w = Window(tmp_path)
    w.show()
    w.activateWindow()
    app.processEvents()
    QTest.keyClick(w, Qt.Key.Key_F2)
    g = w.guide
    assert g.isVisible() and g.picker.count() == 4
    for i, expected in enumerate(
        ("8 complete roll stops", "800 Hz", "84 identical components", "109.50")
    ):
        g.picker.setCurrentIndex(i)
        assert expected not in g.instructions.toPlainText()
        g.help_button.click()
        assert expected in g.instructions.toPlainText()
    paths = []
    monkeypatch.setattr(w, "load", paths.extend)
    g.examples.click()
    assert [p.name for p in paths] == list(guide.EXAMPLES) and all(
        p.is_file() for p in paths
    )
    assert not g.isVisible()
    w.guide_button.click()
    monkeypatch.setattr(guide.sys, "frozen", True, raising=False)
    monkeypatch.setattr(guide.sys, "executable", str(tmp_path / "PIDTune.exe"))
    monkeypatch.setattr(
        widgets.QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path)
    )
    (tmp_path / guide.EXAMPLES[0]).touch()
    g.examples.click()
    assert len(paths) == 2 and "kept" in g.info.text()
    assert not (tmp_path / "pilot-tests").exists()
    w.close()


def test_pilot_timing_modal_and_no_proof(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from pid_tune.desktop import guide

    w = Window(tmp_path)
    w.show()
    w.open_guide()
    g = w.guide
    ticks = iter([10, 1_520_000_010, 2_000_000_000, 5_000_000_000])
    monkeypatch.setattr(guide, "monotonic_ns", lambda: next(ticks))
    g.begin.click()
    assert not g.isVisible() and not g.picker.isEnabled()
    dialog = widgets.QDialog(w)
    dialog.setModal(True)
    dialog.show()
    app.processEvents()
    QTest.keyClick(dialog, Qt.Key.Key_F8)
    assert g.proof_ms == 1520 and not g.isVisible()
    assert not (tmp_path / "pilot-tests").exists()
    dialog.close()
    w.open_guide()
    g.save.click()
    assert not (tmp_path / "pilot-tests").exists()
    g.outcome.setCurrentIndex(2)
    g.notes.setPlainText("Le pilote confond consigne et gyro.")
    g.save.click()
    folder = tmp_path / "pilot-tests"
    (first,) = folder.glob("*.json")
    report = json.loads(first.read_text())
    assert report["proof_ms"] == 1520 and report["outcome"] == "error"
    assert not report["guide_seen"] and report["exercise"] == 1
    g.picker.setCurrentIndex(3)
    g.begin.click()
    w.open_guide()
    g.help_button.click()
    g.stop.click()
    g.notes.setPlainText("Reference not found")
    g.save.click()
    (second,) = set(folder.glob("*.json")) - {first}
    missing = json.loads(second.read_text())
    assert missing["guide_seen"] and missing["exercise"] == 4
    assert missing["proof_ms"] is None and missing["elapsed_ms"] == 3000
    assert missing["outcome"] == "no_proof"
    w.close()


def test_pilot_retry_and_close(tmp_path, app):
    w = Window(tmp_path)
    w.show()
    w.open_guide()
    g = w.guide
    g.begin.click()
    g.finish(True)
    g.outcome.setCurrentIndex(1)
    g.notes.setPlainText("Observation")
    folder = tmp_path / "pilot-tests"
    folder.touch()
    g.save.click()
    assert "failure" in g.info.text() and g.notes.toPlainText() == "Observation"
    g.discard.click()
    assert not g.notes.toPlainText()
    g.begin.click()
    w.close()
    assert g.start_ns is None and folder.read_bytes() == b""


def test_guided_navigation_and_expert_return(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    w = Window(tmp_path / "cache")
    w.resize(1440, 940)
    w.show()
    w.activateWindow()
    app.processEvents()
    assert w.guided and w.sidebar.isVisible()
    assert all(not button.isEnabled() for button in w.sidebar.links.values())
    assert not w.sidebar.flights.isEnabled()
    source = Path(__file__).resolve().parents[1] / "data/blackbox/chirp/8.bbl"
    path = tmp_path / "vol & été.bbl"
    with source.open("rb") as stream:
        path.write_bytes(stream.read(15063) + b"E\xffEnd of log\x00")
    monkeypatch.setattr(
        widgets.QFileDialog, "getOpenFileNames", lambda *a, **kw: ([str(path)], "")
    )
    QTest.keyClick(w, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)
    assert w.worker and not w.sidebar.importer.isEnabled()
    assert w.worker.wait(10000)
    app.processEvents()
    assert w.sidebar.links[w.summary].isChecked()
    assert w.tabs.isVisible() and not w.tabs.tabBar().isVisible()
    assert w.sidebar.flights.isEnabled()
    session = w.explorer.session
    assert session["frames"] == 256
    w.heading.next.click()
    assert w.sidebar.links[w.diagnostics].isChecked()
    w.heading.next.click()
    assert w.tabs.currentWidget() is w.settings
    w.sidebar.links[w.before_after].click()
    assert w.before_after.isVisible() and not w.before_after.compare.isEnabled()
    w.sidebar.expert.click()
    assert w.tabs.tabBar().isVisible() and w.sessions.isVisible()
    assert w.tabs.currentWidget() is w.before_after
    w.tabs.setCurrentWidget(w.explorer)
    reference = w.explorer.reference()
    w.mode_button.click()
    assert w.guided and w.tabs.currentWidget() is w.summary
    w.sidebar.expert.click()
    assert w.tabs.currentWidget() is w.explorer
    assert w.explorer.session is session and w.explorer.reference() == reference
    w.mode_button.click()
    w.routes[2].trigger()
    assert not w.guided and w.tabs.currentWidget() is w.pid
    w.mode_button.click()
    w.resize(960, 640)
    app.processEvents()
    assert w.sidebar.compact
    w.sidebar.links[w.diagnostics].click()
    assert w.heading.heading.text() == "Diagnostics"
    assert w.sidebar.links[w.diagnostics].accessibleName() == "Diagnostics"
    w.resize(1440, 940)
    app.processEvents()
    assert w.sidebar.links[w.diagnostics].text() == "Diagnostics"
    wait_import(w, [tmp_path / "missing.bbl", path])
    w.sidebar.flight_menu()
    actions = w.sidebar.flights.menu().actions()
    assert actions[1].isChecked()
    actions[0].trigger()
    assert not w.heading.isVisible() and not w.sidebar.links[w.summary].isEnabled()
    assert w.title.isVisible() and "missing" in w.flight_header.filename
    actions[1].trigger()
    assert w.heading.isVisible() and w.sidebar.links[w.summary].isEnabled()
    w.close()


def test_welcome_and_retry(app, tmp_path, monkeypatch):
    from pid_tune.desktop import welcome

    w = Window(tmp_path / "cache")
    w.show()
    home = w.welcome
    assert home.drone.renderer().isValid()
    home.highlight(True)
    assert home.drop.property("dragging")
    home.highlight(False)
    monkeypatch.setattr(welcome, "example_folder", lambda: tmp_path)
    home.example.click()
    assert "not found" in home.headline.text()
    assert w.worker is None and home.browse.isEnabled()
    wait_import(w, [tmp_path / "wrong.txt"])
    assert w.retry.isVisible() and "BBL or BFL" in w.subtitle.text()
    path = tmp_path / "journal.bfl"
    with (Path(__file__).resolve().parents[1] / "data/blackbox/chirp/8.bbl").open(
        "rb"
    ) as stream:
        path.write_bytes(stream.read(15063) + b"E\xffEnd of log\x00")
    monkeypatch.setattr(
        widgets.QFileDialog,
        "getOpenFileNames",
        lambda *a, **kw: ([str(path), str(path), str(tmp_path / "missing.bbl")], ""),
    )
    w.retry.click()
    assert not w.retry.isEnabled() and not home.example.isEnabled()
    assert w.worker.wait(10000)
    app.processEvents()
    assert "Partial import" in w.status.text() and "2 without data" in w.status.text()
    assert w.sessions.currentRow() == 0 and not w.retry.isVisible()
    assert w.dashboard.pending
    w.explorer.session["free_flight_ranges"] = []
    w.dashboard.invalidate()
    assert "Free Acro" in w.heading.hint.text()
    w.close()


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
def test_welcome_automatic_example_analysis(app, tmp_path, monkeypatch):
    from pid_tune.desktop.guide import EXAMPLES

    w = Window(tmp_path / "cache")
    w.show()
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    w.dashboard.finished.connect(loop.quit)
    w.loaded.connect(w.sidebar.links[w.settings].click)
    timer.start(60000)
    w.welcome.example.click()
    loop.exec()
    assert w.tabs.currentWidget() is w.settings
    assert w.explorer.session["file"] == EXAMPLES[0]
    assert list(w.dashboard.results) == ["events", "diagnostics", "tracking", "advisor"]
    w.sidebar.links[w.summary].click()
    assert "Analysis completed" in w.heading.hint.text()
    health = w.dashboard.health
    assert health.first == "notches.rpm/roll"
    assert w.guided_settings.current.text() == "26"
    suggestions = w.dashboard.results["advisor"][0]["plan"]
    assert not suggestions["synthesis"]["proposals"]
    from pid_tune.desktop.flight_plan import setting_plan
    from pid_tune.desktop.setting_rows import filters, gains

    pid = list(gains(w.explorer.session, suggestions, "roll"))
    assert [r.target for r in pid[:3]] == ["32", "50", "—"]
    assert pid[0].tone == "warn" and pid[0].blockers
    assert suggestions["effort"]["roll"]["focus"] == "residual"
    assert "Most of the error remains" in pid[0].tip
    assert (
        "Low confidence"
        in setting_plan(w.explorer.session, "roll", 0, pid[0], None).decision
    )
    stages = list(filters(w.explorer.session, suggestions, "roll"))
    assert [r.target for r in stages[:4]] == ["—", "760 Hz", "—", "115 Hz"]
    assert "dB" in stages[3].why and stages[3].exploratory
    assert "115–117 Hz" in stages[3].why
    assert "different axis" in stages[3].why
    assert "Same suggestion" in pid[0].why
    assert "80–300 Hz" in stages[3].tip
    assert w.guided_settings.check == health.first
    assert w.guided_settings.target.text() == "Not determined"
    assert "3 possible rebounds out of 8" in health.entries[0].detail.text()
    assert health.entries[0].tag.text() == "Check prerequisites"
    assert health.entries[2].tag.text() == "To be considered"
    assert health.entries[4].tag.text() == "Partial"
    from pid_tune.desktop.advisor import AdvisorDialog

    focus = []

    def inspect(dialog):
        focus.append(
            (dialog.rows[dialog.grid.currentRow()], dialog.sources.currentData())
        )
        return 0

    monkeypatch.setattr(AdvisorDialog, "exec", inspect)
    health.action.click()
    guided = w.guided_advisor
    assert guided.isVisible() and guided.picker.currentData() == health.first
    assert guided.total.text() == "27 out of 34" and guided.plot.lines
    guided.proofs.click()
    assert focus[-1][0] is w.dashboard.by_id[health.first]
    w.sidebar.links[w.summary].click()
    health.entries[0].click()
    assert guided.picker.currentData() == "pid.stop/roll"
    assert guided.stops.count() == 8 and len(guided.plot.lines) == 2
    assert guided.total.text() == "3 out of 8"
    assert guided.effort.isVisible()
    assert "5.76 °/s" in guided.effort.text() and "5.73 °/s" in guided.effort.text()
    assert guided.plot.peak is not None
    assert "11.3 %" in guided.median.text() and guided.reading.isVisible()
    ms, speed, _ = guided.plot.peak
    series = guided.plot.lines[0]
    assert series.rows[0][series.x.searchsorted(ms)] == pytest.approx(speed)
    assert speed < 0 and series.x[-1] == 250
    guided.plot.zoom.click()
    assert series.x[guided.plot.first] == 0
    target = tmp_path / "vol réel.html"
    monkeypatch.setattr(
        widgets.QFileDialog, "getSaveFileName", lambda *a: (str(target), "")
    )
    assert w.html_action.isEnabled()
    w.html_action.trigger()
    report = target.read_text(encoding="utf-8")
    assert "11.3 %" in report and "3 out of 8" in report
    assert "Delay and effort" in report and "80–300 Hz" in report
    assert "different axis" in report and "19.46 %" in report
    assert "212.836 s" in guided.incident.text()
    assert "data:image/png;base64," in report
    assert "No completed comparison" in report
    assert guided.plot.zoom.isChecked() and series.x[guided.plot.first] == 0
    assert guided.value.text() == "Current · 33"
    assert guided.goal.text() == "Low confidence · 32 (-1) · unvalidated"
    assert guided.parent_check.isVisible()
    guided.stops.setCurrentIndex(guided.strip.hits.index(False))
    assert "does not meet" in guided.explanation.text()
    assert guided.plot.peak is None and not guided.plot.zoom.isChecked()
    passage = guided.stops.currentData()
    guided.proofs.click()
    assert focus[-1][0] is w.dashboard.by_id["pid.stop/roll"]
    assert (
        focus[-1][1]
        == w.dashboard.results["advisor"][0]["passages"][passage]["reference"]
    )
    assert guided.stops.currentData() == passage
    w.heading.next.click()
    assert w.raw_settings.item(w.raw_settings.currentRow(), 0).text() == "rollPID"
    assert w.guided_settings.title.text() == "P · Responsiveness"
    w.guided_settings.diagnostic.click()
    assert guided.picker.currentData() == "pid.stop/roll"
    guided.parent_check.click()
    assert guided.picker.currentData() == health.first
    w.sidebar.links[w.summary].click()
    health.steps[1].click()
    assert w.tabs.currentWidget() is w.diagnostics
    assert w.diagnostics.result is w.dashboard.results["diagnostics"][0]
    w.sidebar.links[w.summary].click()
    health.action.click()
    guided.show_peak.click()
    assert w.tabs.currentWidget() is w.explorer
    assert w.explorer.axis.currentIndex() == 2
    assert w.explorer.plot.pins == [suggestions["robustness"]["peak"]["anchor"]]
    w.close()


def test_guided_import_priorities():
    from pid_tune.desktop.window import analysis_priority

    session = {
        "frames": 256,
        "free_flight_ranges": [[0, 256]],
        "capabilities": {"clock_valid": True},
        "status": "decoded",
    }
    partial = dict(session, status="partial")
    invalid = dict(session, capabilities={"clock_valid": False})
    assert (
        analysis_priority(session)
        > analysis_priority(partial)
        > analysis_priority(invalid)
    )
    assert analysis_priority(invalid) == analysis_priority(
        dict(session, free_flight_ranges=[])
    )
    assert analysis_priority(invalid) > analysis_priority({"status": "error"})


def test_guided_health_layout_and_recovery(app, tmp_path):
    w = Window(tmp_path / "cache")
    w.show()
    path = tmp_path / "test.bbl"
    with (Path(__file__).resolve().parents[1] / "data/blackbox/chirp/8.bbl").open(
        "rb"
    ) as stream:
        path.write_bytes(stream.read(15063) + b"E\xffEnd of log\x00")
    wait_import(w, [path])
    panel = w.dashboard
    health = panel.health
    assert health.isVisible() and not panel.grid.isVisible()
    health.action.click()
    assert "Rerun" in health.action.text()
    assert not panel.pending
    assert all(row.target is None for row in health.rows)
    for width, height in [(1440, 940), (960, 640)]:
        w.resize(width, height)
        app.processEvents()
        app.processEvents()
        assert health.horizontalScrollBar().maximum() == 0
        for button in health.entries + health.steps:
            assert button.height() >= 64
            assert button.detail.height() >= button.detail.fontMetrics().height()
    w.sidebar.expert.click()
    assert panel.grid.isVisible() and w.overview.isVisible() and not health.isVisible()
    w.mode_button.click()
    assert health.isVisible() and not w.overview.isVisible()
    w.explorer.session["free_flight_ranges"] = []
    panel.invalidate()
    assert "another flight" in health.action.text()
    assert not health.first and all(row.tone == "neutral" for row in health.rows)
    health.steps[2].click()
    assert w.tabs.currentWidget() is w.settings
    w.close()


def test_guided_targets_require_current_matching_qualified_gain(app):
    from pid_tune.desktop.guided_advisor import target

    parameter = {"key": "rollPID.P", "value": 33, "state": "present"}
    row = {
        "parameter": "rollPID.P",
        "current": 33,
        "reason": "qualified",
        "proposal": {"first_trial": 34, "lower": 34, "upper": 35},
    }
    plan = {"gains": {"rows": [row]}}
    assert "34 to 35" in target(plan, parameter, "confirm")
    for status in ("blocked", "insufficient", "clear", "optional"):
        assert target(plan, parameter, status) == "No targets validated"
    assert target(plan, dict(parameter, value=31), "confirm") == "No targets validated"
    assert (
        target(plan, dict(parameter, state="invalid"), "confirm")
        == "No targets validated"
    )
    row["reason"] = "no_calibration"
    assert target(plan, parameter, "confirm") == "No targets validated"


def test_settings_targets_are_bound_to_plan_axis_and_value(app):
    from pid_tune.blackbox.settings import resolve
    from pid_tune.desktop.setting_rows import gains

    session = {"parameters": resolve({"rollPID": "33,52,26"}, "2025.12.x")}
    proposal = {
        "parameter": "rollPID.D",
        "current": 26,
        "axes": ["roll"],
        "lower": 27,
        "upper": 28,
        "first_trial": 27,
        "confidence": "validated_in_domain",
    }
    row = {
        "axis": "roll",
        "gain": "D",
        "parameter": "rollPID.D",
        "current": 26,
        "reason": "qualified",
        "proposal": proposal,
        "blocked_by": [],
    }

    def damping(axis="roll", **changes):
        plan = {"gains": {"rows": [dict(row, **changes)]}}
        return list(gains(session, plan, axis))[2]

    assert damping().target == "27 to 28"
    assert "(+1)" in damping().why
    assert damping("pitch").current == "—"
    assert damping("pitch").target == "—"
    assert damping(reason="no_calibration").target == "—"
    assert damping(blocked_by=["motors.low/roll"]).target == "—"
    for change in (
        {"axes": ["pitch"]},
        {"current": 25},
        {"first_trial": 29},
        {"parameter": "rollPID.I"},
        {"confidence": None},
    ):
        assert damping(proposal=dict(proposal, **change)).target == "—"


def test_settings_navigation_and_session_reset(two_flights, app, monkeypatch):
    from pid_tune.desktop.flight_plan import FlightPlan

    w, flights = two_flights
    w.set_guided(True)
    w.sidebar.links[w.settings].click()
    g = w.guided_settings
    assert w.settings.currentWidget() is g
    for axis in range(3):
        g.axis.setCurrentIndex(axis)
        for group, count in enumerate((5, 6, 8)):
            g.groups.setCurrentIndex(group)
            assert g.grid.rowCount() == count
            for i, row in enumerate(g.rows):
                g.grid.setCurrentCell(i, 0)
                assert g.current.text() == row.current
                assert g.target.text() == "Not determined"
                assert g.role.text() and g.tip.text()
                layout = g.grid.cellWidget(i, 3).layout()
                assert layout.itemAt(0).widget().text() == row.decision
                assert g.grid.item(i, 3).sizeHint().width() >= layout.sizeHint().width()
    g.focus("filters.attenuation/pitch")
    assert g.axis.currentData() == "pitch" and g.title.text() == "Gyro LPF 2"
    g.refresh()
    assert g.title.text() == "Gyro LPF 2"
    g.compare.click()
    assert w.tabs.currentWidget() is w.before_after
    w.sidebar.links[w.settings].click()
    plans = []

    def use_active(dialog):
        plans.append(dialog.plan)
        return dialog.DialogCode.Accepted

    monkeypatch.setattr(FlightPlan, "exec", use_active)
    w.heading.next.click()
    assert "Pitch" in plans[0].source and "Gyro LPF 2" in plans[0].source
    assert "motor speeds" in plans[0].during
    assert "Keep" in plans[0].decision
    assert w.before_after.tracked == (1, "gyro_lpf2")
    assert "Gyro LPF 2" in w.before_after.summaries[0].text()
    assert w.tabs.currentWidget() is w.before_after
    wait_import(w, [flights[1]])
    assert g.axis.currentData() == "roll" and g.title.text() == "D · Damping"
    assert g.session is w.explorer.session and g.origin is None
    w.set_guided(False)
    assert w.settings.currentWidget() is w.raw_settings


def test_guided_comparison_rejects_late_results(two_flights, app, monkeypatch):
    from pid_tune.analysis.before_after import GRID, Result
    from pid_tune.desktop import before_after

    w, files = two_flights
    wait_import(w, files)
    w.set_guided(True)
    p = w.before_after
    w.sidebar.links[p].click()
    p.a.setCurrentIndex(0)
    p.b.setCurrentIndex(0)
    assert not p.run.isEnabled()
    p.b.setCurrentIndex(1)
    assert not p.run.isEnabled()
    p.confirm.click()
    assert p.run.isEnabled()
    result = Result(2, (GRID, GRID), ((0, 3), (None, None), (4, 2), (1, 3)))
    monkeypatch.setattr(before_after, "compare", lambda *a, **kw: result)
    p.run.click()
    assert p.worker.wait(10000)
    p.axis.setCurrentIndex(1)
    app.processEvents()
    assert p.result is None and not p.plot.lines
    assert p.run.isEnabled()
    p.run.click()
    assert p.worker.wait(10000)
    app.processEvents()
    assert p.result is result and len(p.plot.lines) == 2
    assert p.tiles[0].delta.text() == "—"
    assert p.tiles[1].value.text() == "—"
    assert p.tiles[2].delta.text() == "-50 %"
    assert "noise" in p.warning.text()
    monkeypatch.setattr(before_after.ConfigurationDialog, "exec", lambda self: 0)
    p.details()
    w.heading.next.click()
    assert p.a.currentIndex() == 1 and p.b.currentIndex() == -1
    assert p.result is None and not p.confirm.isChecked()
    calls = []
    monkeypatch.setattr(w, "open_checks", lambda **kw: calls.append(kw))
    from pid_tune.desktop.flight_plan import FlightPlan

    def open_form(dialog):
        assert p.flights[1]["file"] in dialog.plan.source
        assert "pitch" in dialog.plan.during
        dialog.checks.click()
        return dialog.result()

    monkeypatch.setattr(FlightPlan, "exec", open_form)
    p.checks.click()
    assert calls == [{"session": p.flights[1], "axis": 1, "rule": "pid.stop"}]


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
def test_guided_comparison_real_stops(tmp_path, app):
    root = Path(__file__).resolve().parents[1] / "data/blackbox/chirp"
    w = Window(tmp_path / "cache")
    w.show()
    w.set_guided(False)
    loop = QEventLoop()
    w.loaded.connect(loop.quit)
    for name in ("20250907_aosmini_00.bbl", "20250918_aosmini_00.bbl"):
        w.load([root / name])
        QTimer.singleShot(90000, loop.quit)
        loop.exec()
        assert not w.worker
    p = w.before_after
    assert (p.a.currentIndex(), p.b.currentIndex()) == (0, 1)
    p.confirm.setChecked(True)
    p.run.click()
    assert p.worker.wait(30000)
    app.processEvents()
    assert p.result.count == 4
    assert p.result.metrics[0] == pytest.approx((0.59, 0.45), abs=0.01)
    assert p.result.metrics[3][1] > p.result.metrics[3][0]
    assert p.pair.count() == 5
    from pid_tune.desktop.pilot_report import comparison

    section = comparison(w, w.explorer.session)
    assert "4 comparable stops" in section and "0.45 %" in section
    assert "data:image/png;base64," in section
    unrelated = {"sha256": "other", "offset": 0}
    assert "No completed comparison" in comparison(w, unrelated)
    cards = [tile.value.text() for tile in p.tiles]
    for i, pair in enumerate(p.result.pairs, 1):
        p.pair.setCurrentIndex(i)
        assert "this pair" in p.note.text()
        for line, sample in zip(p.plot.lines, pair, strict=True):
            assert line.rows[0] is sample.curve
            assert sample.relative_s > 0
    assert [tile.value.text() for tile in p.tiles] == cards
    p.pair.setCurrentIndex(0)
    assert p.plot.lines[0].rows[0] is p.result.curves[0]
    p.axis.setCurrentIndex(2)
    p.run.click()
    assert p.worker.wait(30000)
    app.processEvents()
    assert not p.result and "No comparable stop" in p.note.text()
    assert not p.plot.lines and not p.pair.count()
    from pid_tune.analysis.witnesses import source
    from pid_tune.desktop.setting_history import SettingHistory
    from pid_tune.desktop.trends import Trends
    from pid_tune.storage import profiles

    profile = profiles.save(w.cache, profiles.Hardware("AOS Mini"))
    for flight in profiles.live_flights(w.cache, w.entries):
        profiles.associate(w.cache, flight, profile)
    w.sessions.setCurrentRow(0)
    w.guided_settings.refresh()
    history = SettingHistory(
        w.guided_settings, profiles.setting_history(w.cache, source(w.entries[0]))
    )
    assert history.trends.isEnabled()
    from pid_tune.desktop.personal import Personal

    assistant = Personal(w.guided_settings)
    assert assistant.book.reference.key == source(w.entries[0])
    assert len(assistant.flights) == 1 and not assistant.run.isEnabled()
    assert not assistant.preview.isEnabled()
    from pid_tune.advisor.multivol import coverage

    roll, yaw = coverage(w.cache, w.entries, ("roll", "yaw"), 5)
    from pid_tune.analysis.release import release

    assert not roll.medians and not yaw.medians
    assert roll.count == 4 and "4 matched maneuvers out of 5" in roll.issue
    for side in (0, 1):
        timings = [
            release(d.stop) for d in roll.details if d.side == side and not d.reasons
        ]
        assert any(
            t.half_ms is not None
            and -150 < t.half_ms < 0
            and t.duration_ms is not None
            and t.duration_ms > 0
            for t in timings
        )
    for side in (0, 1):
        chosen = [d for d in roll.details if d.side == side and not d.reasons]
        assert len(chosen) == 4
        assert all(len(d.stop.inputs.series[0]) == 151 for d in chosen)
        assert all(
            any(
                o.side != side and o.seconds == d.partner and o.partner == d.seconds
                for o in roll.details
            )
            for d in chosen
        )
    assert all(d.reasons for d in yaw.details)
    assert yaw.count == 0 and "No comparable stop" in yaw.issue
    assert "Ctrl+O" in assistant.message.text()
    from pid_tune.desktop.repeatability import Balance

    balance = Balance(assistant)
    assert not balance.choice.isEnabled()
    assert balance.uncertainty.grid.item(0, 2).text() == "—"
    balance.tabs.setCurrentWidget(balance.effects)
    assert balance.effects.grid.item(0, 7).text() == "Insufficient data"
    assert balance.effects.grid.item(0, 6).text() == "—"
    assert balance.effects.inputs["rebound"].isEnabled()
    assert balance.uncertainty.grid.horizontalHeaderItem(3).text().endswith("n = 0")
    assert "Incomplete" in balance.verdict.text()
    assert "two flights" in balance.next_step.text()
    assert w.entries[0]["file"] in balance.plan.source
    assert "12 files" in balance.plan.before
    balance.tabs.setCurrentIndex(2)
    assert not balance.finder.use.isEnabled()
    assert balance.finder.grid.rowCount() == 2
    assert "Missing" in balance.finder.message.text()
    assert "Repetition A/A" in balance.plan.decision
    balance.tabs.setCurrentIndex(1)
    assert "Complete" in balance.sensitivity.summary.text()
    assert balance.sensitivity.grid.rowCount() == 0
    balance.close()
    assistant.close()
    dialog = Trends(history, w.guided_settings)
    dialog.worker.start()
    assert dialog.worker.wait(30000)
    app.processEvents()
    assert dialog.mode.isEnabled() and dialog.grid.rowCount() == 2
    assert dialog.advice.selection() is None
    dialog.mode.setCurrentIndex(1)
    assert "4 common maneuvers" in dialog.advice.selection()[0].summary
    assert [dialog.grid.item(i, 2).text() for i in range(2)] == ["4", "4"]
    assert [dialog.grid.item(i, 3).text() for i in range(2)] == ["0.59 %", "0.45 %"]
    dialog.mode.setCurrentIndex(2)
    assert dialog.ranges.grid.rowCount() == 2
    assert "No targets validated" in dialog.message.text()
    assert dialog.ranges.steps[dialog.active].status == "active"
    from pid_tune.advisor.uncertainty import rebound_interval

    estimate = rebound_interval(dialog.ranges.steps, dialog.worker.result[1])
    assert estimate.count <= 1 and estimate.bounds is None
    dialog.mode.setCurrentIndex(dialog.rank_tab)
    assert dialog.advice.selection() is None
    assert dialog.ranking.grid.rowCount() == 1
    assert "n = 2" in dialog.ranking.grid.item(0, 1).text()
    assert dialog.ranking.grid.item(0, 3).text() == "—"
    assert not dialog.ranking.compare.isEnabled()
    assert not dialog.ranking.breakdown.isEnabled()
    for goal in range(5):
        dialog.ranking.goal.setCurrentIndex(goal)
        assert "Only one comparable" in dialog.ranking.grid.item(0, 4).text()
    dialog.mode.setCurrentIndex(0)
    assert dialog.ranges.isHidden() and not dialog.grid.isHidden()
    dialog.close()
    from pid_tune.desktop.asymmetry import Asymmetry

    directions = Asymmetry(w, w.cache, w.entries[0], "roll")
    directions.worker.start()
    assert directions.worker.wait(30000)
    app.processEvents()
    assert directions.result.count == 2
    assert directions.pair.count() == 3
    assert directions.worker.result["roll"].differences()[1] == pytest.approx(5.992)
    directions.pair.setCurrentIndex(1)
    assert directions.plot.lines[0].rows[0] is directions.result.pairs[0][0].curve
    directions.mode.setCurrentIndex(2)
    assert not directions.result and not directions.plot.lines
    assert not directions.pair.isEnabled()
    assert directions.advice.selection() is None
    directions.mode.setCurrentIndex(1)
    assert directions.result.count == 2 and directions.pair.currentIndex() == 0
    assert directions.advice.selection()[0].axis == "pitch"
    directions.close()
    from pid_tune.desktop.propwash import Propwash

    wash = Propwash(w, w.cache, w.entries[0], "roll")
    wash.worker.start()
    assert wash.worker.wait(30000)
    app.processEvents()
    assert wash.picker.count() == 48
    assert sum(r.status == "transient" for r in wash.rows) == 2
    assert wash.rows[0].seconds == pytest.approx(210.825884)
    assert wash.rows[0].controls == 17
    assert len(wash.plot.lines) == 3
    wash.mode.setCurrentIndex(1)
    assert wash.picker.currentData() == pytest.approx(210.825884)
    assert wash.advice.picker.count() == 3
    wash.advice.picker.setCurrentIndex(1)
    evidence, setting = wash.advice.selection()
    assert setting == (1, "dterm_lpf1") and evidence.axis == "pitch"
    assert "210.83 s" in evidence.summary
    wash.direction.setCurrentIndex(2)
    assert wash.rows and all(r.change < 0 for r in wash.rows)
    wash.close()
    view = w.guided_settings
    view.from_evidence(evidence, setting)
    assert (
        view.axis.currentData() == "pitch"
        and view.rows[view.grid.currentRow()].key == "dterm_lpf1"
    )
    assert (
        evidence.summary in view.banner.text()
        and evidence.summary in view.current_plan().text()
    )
    assert view.target.text() == "Not determined"
    view.axis.setCurrentIndex(0)
    assert evidence.summary not in view.banner.text() and not view.context
    w.close()


def test_guided_header_and_help(two_flights, app, monkeypatch):
    from pid_tune.desktop.guided_header import GuidedHelp

    w, files = two_flights
    wait_import(w, files)
    w.set_guided(True)
    header = w.flight_header
    header.populate()
    choices = [a for a in header.picker.menu().actions() if a.isCheckable()]
    assert len(choices) == 2
    choices[1].trigger()
    assert w.sessions.currentRow() == 1
    assert files[1].name in header.filename
    assert "not confirmed" in header.picker.toolTip()
    assert w.export_action.isEnabled() and not w.save.isVisible()
    seen = []

    def follow(dialog):
        seen.append(dialog.title.text())
        dialog.action.click()

    monkeypatch.setattr(GuidedHelp, "exec", follow)
    w.sidebar.links[w.summary].click()
    w.help_button.click()
    assert w.tabs.currentWidget() is w.diagnostics
    w.mode_button.click()
    assert w.tabs.currentWidget() is w.settings
    w.guided_settings.axis.setCurrentIndex(1)
    w.help_button.click()
    assert w.tabs.currentWidget() is w.before_after
    assert w.before_after.axis.currentIndex() == 1
    assert seen == ["Overview", "Diagnostics", "Settings"]
    w.sidebar.expert.click()
    assert (
        not header.isVisible() and not w.help_button.isVisible() and w.save.isVisible()
    )


def test_reference_persistence_and_profile_isolation(two_flights, app, monkeypatch):
    from pid_tune.desktop import before_after
    from pid_tune.storage import profiles

    w, files = two_flights
    wait_import(w, files)
    profile = profiles.save(w.cache, profiles.Hardware("Test & vol", size_in=3.5))
    for f in profiles.live_flights(w.cache, w.entries):
        profiles.associate(w.cache, f, profile)
    w.dashboard.profile()
    w.refresh_shell()
    assert w.flight_header.label == "Test & vol 3.5″"
    p = w.before_after
    p.bind()
    p.a.setCurrentIndex(0)
    p.b.setCurrentIndex(1)
    p.result = object()
    p.promote()
    assert p.saved == {1} and p.a.currentIndex() == 1
    wait_import(w, list(reversed(files)))
    assert p.saved == {0} and p.a.currentIndex() == 0
    assert p.b.currentIndex() == 1 and not p.confirm.isChecked()
    other = profiles.save(w.cache, profiles.Hardware("Autre drone"))
    profiles.associate(w.cache, profiles.live_flights(w.cache, w.entries)[0], other)
    p.bind()
    assert not p.saved
    profiles.associate(w.cache, profiles.live_flights(w.cache, w.entries)[0], profile)
    p.bind()
    assert p.saved == {0}
    p.forget.click()
    p.bind()
    assert not p.saved
    monkeypatch.setattr(before_after, "write_settings", lambda *a: False)
    p.result = object()
    p.promote()
    assert not p.saved and "impossible" in p.reference.text()


def test_guided_stop_readout_and_zoom(app):
    import numpy as np
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from pid_tune.desktop.series import Series
    from pid_tune.desktop.stop_plot import StopPlot

    plot = StopPlot()
    plot.resize(540, 250)
    t = np.array([-80.0, -1.0, 0.0, 8.0, 50.0, 150.0])
    plot.stops([Series(t, (t,)), Series(t, (-t,))], ("A", "B"))
    plot.show()
    app.processEvents()
    QTest.keyClick(plot, Qt.Key.Key_Right)
    assert plot.cursor_index == 2
    QTest.keyClick(plot, Qt.Key.Key_Right)
    assert "8 ms" in plot.readout() and "B -8" in plot.readout()
    plot.zoom.click()
    assert plot.first == 2 and not plot.readout()
    QTest.keyClick(plot, Qt.Key.Key_Left)
    QTest.keyClick(plot, Qt.Key.Key_Left)
    assert plot.cursor_index == 2
    left, width = plot.x_geometry()
    QTest.mouseMove(plot.windowHandle(), QPoint(left + width - 1, 70))
    assert "150 ms" in plot.readout()
    assert not plot.grab().isNull()
    QTest.keyClick(plot, Qt.Key.Key_Escape)
    assert not plot.readout()
    plot.display([], (), "", "")
    assert plot.zoom.isHidden() and not plot.names
    plot.close()


def test_next_flight_plan_preserves_advisor_decisions(app, tmp_path, monkeypatch):
    from dataclasses import replace

    from pid_tune.desktop.flight_plan import FlightPlan, setting_plan
    from pid_tune.desktop.setting_rows import Row

    session = {"file": "example.bbl", "index": 2}
    row = Row("D", "D", "26", "", "Priority check.", "Compare stops.", "Blocked")
    plan = setting_plan(session, "roll", 0, row, "notches.rpm/roll")
    assert plan.rule == "notches.rpm"
    assert "Keep" in plan.decision
    assert "26" in plan.source and "Roll" in plan.source
    assert "No numeric target" in plan.before
    trial = replace(
        row, decision="To be tested", target="27 to 28", why="First trial at 27 (+1)."
    )
    plan = setting_plan(session, "roll", 0, trial, None)
    assert plan.rule == "gain.D" and "27 to 28" in plan.decision
    assert "First trial at 27" in plan.before
    assert "Keep" not in plan.text()
    host = Window(tmp_path)
    dialog = FlightPlan(host, plan)
    clipboard = []

    class Clipboard:
        def setText(self, text):
            clipboard.append(text)

    monkeypatch.setattr(widgets.QApplication, "clipboard", lambda: Clipboard())
    dialog.copy.click()
    assert clipboard == [plan.text()]
    dialog.close()
    host.close()


def test_preparation_uses_active_session_without_replacing_saved_reference(
    two_flights, monkeypatch
):
    from pid_tune.desktop.flight_plan import FlightPlan

    w, files = two_flights
    wait_import(w, files)
    w.set_guided(True)
    w.sessions.setCurrentRow(0)
    p = w.before_after
    assert p.store_reference(1, p.identity(1))
    p.a.setCurrentIndex(1)
    p.b.setCurrentIndex(0)
    w.sidebar.links[w.settings].click()
    w.guided_settings.focus("feedforward.attack/pitch")
    monkeypatch.setattr(FlightPlan, "exec", lambda self: self.DialogCode.Rejected)
    w.heading.next.click()
    assert w.tabs.currentWidget() is w.settings and p.a.currentIndex() == 1
    monkeypatch.setattr(FlightPlan, "exec", lambda self: self.DialogCode.Accepted)
    w.heading.next.click()
    assert w.tabs.currentWidget() is p
    assert p.a.currentIndex() == 0 and p.b.currentIndex() == 1
    assert p.axis.currentData() == "pitch" and p.saved == {1}
    assert all("Feedforward" in label.text() for label in p.summaries)
    assert not p.confirm.isChecked()


def test_flight_plan_from_comparison_reports_tradeoff(app):
    from pid_tune.analysis.before_after import Result
    from pid_tune.desktop.flight_plan import comparison_plan

    r = Result(4, (), ((1, 2), (4, 5), (3, 2), (1, 3)))
    plan = comparison_plan(
        {"file": "A.bbl", "index": 1}, "pitch", r, {"file": "B.bbl", "index": 3}, 2
    )
    assert "4 pairs" in plan.before and "Several settings" in plan.before
    assert "B.bbl" in plan.source and "pitch" in plan.during
    assert "D-term noise increase" in plan.after


def test_html_report_is_local_and_session_bound(app, tmp_path, monkeypatch):
    from pid_tune.desktop.pilot_report import render, write_html

    w = Window(tmp_path / "cache")
    w.show()
    assert not w.html_action.isEnabled()
    with pytest.raises(ValueError):
        render(w)
    source = Path(__file__).resolve().parents[1] / "data/blackbox/chirp/8.bbl"
    flight = tmp_path / "vol été & essai.bbl"
    with source.open("rb") as stream:
        flight.write_bytes(stream.read(15063) + b"E\xffEnd of log\x00")
    wait_import(w, [flight, tmp_path / "missing.bbl"])
    assert not w.html_action.isEnabled()
    with pytest.raises(ValueError):
        render(w)
    w.explorer.session["free_flight_ranges"] = []
    w.dashboard.invalidate()
    assert w.html_action.isEnabled()
    w.explorer.session["craft"] = '<script>alert("test")</script>'
    report = render(w)
    assert '<html lang="en">' in report
    assert "01 · Overview" in report and "04 · Comparison" in report
    assert "&lt;script&gt;" in report and "<script" not in report
    assert "vol été &amp; essai.bbl" in report and str(tmp_path) not in report
    assert "default-src 'none'" in report
    for anchor in ("vue", "diagnostic", "reglages", "comparaison"):
        assert f'id="{anchor}"' in report
    assert "No visible checks" in report and "Next flight" in report
    original = flight.read_bytes()
    with pytest.raises(ValueError):
        write_html(flight, report)
    assert flight.read_bytes() == original
    target = tmp_path / "test.htm"
    write_html(target, report)
    monkeypatch.setattr(widgets.QFileDialog, "getSaveFileName", lambda *a: ("", ""))
    w.export_html()
    assert target.read_text(encoding="utf-8") == report
    w.sessions.setCurrentRow(1)
    assert not w.html_action.isEnabled()
    with pytest.raises(ValueError):
        render(w)
    w.close()


def test_setting_history_profile_and_comparison(two_flights, monkeypatch):
    from pid_tune.analysis.witnesses import source
    from pid_tune.desktop.configuration import ConfigurationDialog
    from pid_tune.desktop.setting_history import SettingHistory, recorded
    from pid_tune.storage import profiles

    w, files = two_flights
    wait_import(w, files)
    w.set_guided(True)
    w.sessions.setCurrentRow(0)
    w.sidebar.links[w.settings].click()
    v = w.guided_settings
    v.focus("feedforward.attack/pitch")
    active = source(v.session)
    assert profiles.setting_history(w.cache, active) == []
    empty = SettingHistory(v, [])
    assert not empty.recurrence.isEnabled()
    assert not empty.details.isEnabled() and not empty.compare.isEnabled()
    drone = profiles.save(w.cache, profiles.Hardware("Même nom"))
    other = profiles.save(w.cache, profiles.Hardware("Même nom"))
    a, b = w.entries
    archive = b | {"sha256": "c" * 64, "start_datetime": "2025-12-01T10:00:00+02:00"}
    unrelated = b | {"sha256": "d" * 64}
    profiles.register(w.cache, [archive, unrelated])
    for f in profiles.live_flights(w.cache, [a, b, archive, unrelated]):
        profiles.associate(w.cache, f, other if f.key == source(unrelated) else drone)
    w.before_after.bind()
    history = profiles.setting_history(w.cache, active)
    assert {f.key for f in history} == {active, source(b), source(archive)}
    assert recorded(archive) == "2025-12-01 08:00:00 UTC"
    assert recorded({}) == ""

    inspected = []
    monkeypatch.setattr(
        ConfigurationDialog,
        "exec",
        lambda d: inspected.append([f.key for f in d.flights]),
    )

    from pid_tune.desktop.recurrence import Recurrence

    opened = []
    monkeypatch.setattr(
        Recurrence, "run_analysis", lambda d: opened.append(d.worker.args[1:3])
    )

    def choose(self):
        assert self.recurrence.isEnabled()
        self.recurrence.click()
        sessions, key = opened[-1]
        assert key == active and {source(s) for s in sessions} == {active, source(b)}
        for i, f in enumerate(self.flights):
            if f.key == source(archive):
                self.grid.setCurrentCell(i, 0)
                self.details.click()
                assert inspected[-1] == [source(archive), active]
            else:
                self.grid.setCurrentCell(i, 0)
            assert self.details.isEnabled() == (f.key != active)
            assert self.compare.isEnabled() == (f.key == source(b))
            if f.key == active:
                assert self.grid.item(i, 2).text() == v.current.text()
        self.grid.setCurrentCell(
            next(i for i, f in enumerate(self.flights) if f.key == source(b)), 0
        )
        return self.DialogCode.Accepted

    monkeypatch.setattr(SettingHistory, "exec", choose)
    v.history.click()
    p = w.before_after
    assert w.tabs.currentWidget() is p
    assert list(map(source, p.selected())) == [source(b), active]
    assert p.axis.currentData() == "pitch" and p.tracked == (0, "Feedforward")
    assert not p.saved
    for group in (1, 2):
        v.groups.setCurrentIndex(group)
        choose(SettingHistory(v, history))


def test_context_advice_routes_and_resets(two_flights, monkeypatch):
    from types import SimpleNamespace

    from pid_tune.desktop.context_advice import throttle_evidence
    from pid_tune.desktop.pilot_report import settings
    from pid_tune.desktop.propwash import Propwash

    w, files = two_flights
    wait_import(w, files)
    w.set_guided(True)
    w.sessions.setCurrentRow(0)
    w.guided_check()
    v = w.guided_settings
    s = w.explorer.session
    dialog = Propwash(w.guided_advisor, w.cache, s, "roll")
    bar = dialog.advice
    episode = SimpleNamespace(status="pilot", seconds=5.5, gyro=(1, 42))
    assert throttle_evidence("pitch", episode, "Simultaneous command") is None
    episode.status = "persistent"
    bar.update_evidence(throttle_evidence("pitch", episode, "Prolonged oscillation"))
    assert bar.selection()[1] == (1, "rpm")
    episode.status = "transient"
    bar.update_evidence(throttle_evidence("pitch", episode, "Transitional oscillation"))
    bar.picker.setCurrentIndex(2)
    assert bar.selection()[1] == (2, "gravity")
    monkeypatch.setattr(Propwash, "run_analysis", lambda self: bar.selection())
    w.guided_advisor.propwash.click()
    assert w.tabs.currentWidget() is w.settings and v.axis.currentData() == "pitch"
    assert v.rows[v.grid.currentRow()].key == "gravity"
    assert "5.5 s" in v.banner.text() and "5.5 s" in settings(w, s)
    assert "Keep" in v.current_plan().decision
    v.grid.setCurrentCell(0, 0)
    assert not v.context and "5.5 s" not in v.banner.text()
    v.from_evidence(*bar.selection())
    w.sessions.setCurrentRow(1)
    assert bar.selection() is None
    assert not v.context and "5.5 s" not in v.current_plan().text()
    dialog.close()


def test_successive_imports_keep_flights_for_comparison(two_flights, tmp_path):
    from pid_tune.desktop.navigation import flight_actions

    window, flights = two_flights
    first = window.explorer.session
    wait_import(window, [flights[1]])
    assert window.sessions.count() == 2
    assert window.explorer.session is window.entries[1]
    assert window.entries[0] is first
    second = window.entries[1]
    assert window.compare.isEnabled()
    assert window.before_after.flights == window.entries
    assert window.before_after.a.count() == window.before_after.b.count() == 2
    assert len(window.report["files"]) == 1
    menu = widgets.QMenu()
    flight_actions(window, menu)
    assert len(menu.actions()) == 2
    assert menu.actions()[1].isChecked()
    menu.actions()[0].trigger()
    assert window.explorer.session is first

    wait_import(window, [tmp_path / "absent.bbl"])
    assert window.explorer.session is first
    assert window.compare.isEnabled()
    assert len(window.before_after.flights) == 2
    assert window.entries[-1]["status"] == "error"

    renamed = tmp_path / "renamed.bbl"
    renamed.write_bytes(flights[0].read_bytes())
    wait_import(window, [renamed])
    assert window.sessions.count() == 2
    assert window.explorer.session["file"] == renamed.name
    assert window.explorer.session["cached"]
    assert {s["sha256"] for s in window.entries} == {first["sha256"], second["sha256"]}


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="Real flights")
def test_betaflight4_angle_and_mixed_overview(app, tmp_path, monkeypatch):
    logs = Path(__file__).resolve().parents[1] / "data/blackbox"
    window = Window(tmp_path)
    window.show()
    notices = []
    monkeypatch.setattr(
        widgets.QMessageBox,
        "information",
        lambda parent, title, body: notices.append(body),
    )
    wait_import(window, [logs / "pd_10.bbl"])
    d = window.dashboard
    assert not d.pending and not d.run.isEnabled()
    assert d.health.title.text() == "ANGLE"
    assert "43.3" in d.health.description.text()
    assert "ANGLE" in d.grid.item(0, 1).text()
    d.health.navigate(0)
    assert "Tuning Advisor —" in notices[-1]
    wait_import(window, [logs / "btfl_001.bbl"])
    assert d.run.isEnabled()
    d.health.navigate(0)
    assert "ANGLE" in notices[-1] and "Tuning Advisor ✓" in notices[-1]
    assert "109.3" in notices[-1]
    window.close()


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="Real flights")
def test_tracking_peaks_navigation(app, tmp_path, monkeypatch):
    from pid_tune.desktop.tracking_peaks import PeakDialog

    logs = Path(__file__).resolve().parents[1] / "data/blackbox"
    window = Window(tmp_path)
    window.show()
    wait_import(window, [logs / "btfl_001.bbl"])
    health = window.dashboard.health
    assert not health.tracking.isHidden()
    session = window.explorer.session
    target = session["tracking_sensitivity"]["angle"]["roll"]["peak"]

    def select_angle(dialog):
        assert dialog.grid.rowCount() == 6
        dialog.grid.setCurrentCell(3, 0)
        assert dialog.grid.item(3, 0).text() == "ANGLE"
        assert "109.34" in dialog.grid.item(3, 2).text()
        assert "233 / 297" in dialog.detail.text()
        return 1

    monkeypatch.setattr(PeakDialog, "exec", select_angle)
    health.inspect_tracking()
    assert window.tabs.currentWidget() is window.explorer
    plot = window.explorer.plot
    assert plot.pins == [target["frame"]]
    assert plot.traces.interval(plot.start, plot.end) == (
        target["first"],
        target["stop"],
    )
    assert "gyroADC[0]" in plot.traces.channels
    window.close()


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="Real flights")
def test_sweep_dialog(app, tmp_path):
    from PySide6.QtCore import Qt

    from pid_tune.desktop.sweeps import SweepDialog

    logs = Path(__file__).resolve().parents[1] / "data/blackbox"
    window = Window(tmp_path)
    window.show()
    wait_import(
        window, [logs / f"{k}.bbl" for k in ("pd_06", "pd_08", "pd_10", "4s", "ff_05")]
    )
    page = window.before_after
    assert page.sweeps.isEnabled()
    dialog = SweepDialog(page, window.cache, page.flights)
    dialog.show()
    loop = QEventLoop()
    dialog.worker.finished.connect(loop.quit)
    QTimer.singleShot(10000, loop.quit)
    loop.exec()
    assert dialog.worker is None
    assert dialog.series.currentText().startswith("D · ANGLE")
    assert dialog.scores.rowCount() == 3
    assert dialog.classes.rowCount() > 0
    assert dialog.settings.rowCount() == 3
    dialog.tabs.setCurrentIndex(1)
    assert dialog.effort.columnCount() == 3
    assert dialog.effort.item(4, 0).text() == "13.2"
    assert dialog.effort.item(5, 0).text().startswith("8.87")
    assert dialog.effort.item(14, 0).text() == "1"
    dialog.axis.setCurrentIndex(1)
    assert dialog.scores.item(0, 1).text() == "60 %"
    assert "47/25/20" in dialog.scores.item(0, 2).text()
    for i, s in enumerate(dialog.samples):
        if s.session["file"] == "4s.bbl":
            dialog.list.item(i).setCheckState(Qt.CheckState.Checked)
    assert "15 %" in dialog.warning.text()
    assert dialog.classes.rowCount() == 0 and dialog.scores.item(0, 4).text() == "—"
    for i, s in enumerate(dialog.samples):
        if s.mode == "acro":
            dialog.list.item(i).setCheckState(Qt.CheckState.Checked)
    assert "Different flight modes" in dialog.warning.text()
    dialog.close()
    window.close()


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
def test_recurrence_real_aosmini(app, tmp_path, monkeypatch):
    from contextlib import closing

    from pid_tune.desktop.recurrence import Recurrence
    from pid_tune.importer import Library
    from pid_tune.storage import profiles

    data = Path(__file__).resolve().parents[1] / "data/blackbox/chirp"
    with closing(Library(tmp_path)) as library:
        sessions = []
        for name in (
            "20250907_aosmini_00",
            "20250918_aosmini_00",
            "20250918_aosmini_01",
        ):
            entry = library.import_file(data / (name + ".bbl"))
            sessions.append(
                dict(entry["sessions"][0], file=entry["file"], sha256=entry["sha256"])
            )
        cache = library.cache.path
        profile = profiles.save(cache, profiles.Hardware("AOS Mini"))
        flights = profiles.live_flights(cache, sessions)
        for f in flights:
            profiles.associate(cache, f, profile)
        dialog = Recurrence(None, cache, sessions, flights[0].key)
        dialog.show()
        dialog.worker.start()
        assert dialog.worker.wait(90000)
        app.processEvents()
        result = dialog.worker.result
        assert result, dialog.worker.error
        assert result.others[1].issue == "settings"
        assert result.support("rollPID.P") == (0, 1)
        assert len(result.active.trials) == 6
        assert sum(result.support(k)[0] for k in result.active.trials) == 5
        assert dialog.details.item(1, 4).text() == "Absent"
        assert dialog.details.item(2, 4).text() == "Recorded settings differ"
        row = dialog.keys.index("dterm_lpf2_static_hz")
        dialog.summary.setCurrentCell(row, 0)
        assert dialog.summary.item(row, 4).text() == "1 / 1"
        assert dialog.details.item(1, 3).text() == "115–117 Hz"
        assert "different axis" in dialog.note.text()
        dialog.details.setCurrentCell(1, 0)
        assert "Same suggestion" in dialog.note.text()
        from pid_tune.desktop.gesture_check import GestureCheck

        opened = []
        monkeypatch.setattr(
            GestureCheck, "run_analysis", lambda check: opened.append(check)
        )
        dialog.details.setCurrentCell(2, 0)
        assert not dialog.gestures.isEnabled()
        dialog.details.setCurrentCell(1, 0)
        assert dialog.gestures.isEnabled()
        dialog.gestures.click()
        check = opened.pop()
        check.show()
        check.worker.start()
        assert check.worker.wait(60000)
        app.processEvents()
        assert [r.count for r in check.worker.result] == [4, 2, 0]
        assert check.grid.item(0, 4).text() == "21.37 → 17.42"
        assert check.grid.item(1, 4).text() == "11.18 → 15.06"
        assert check.grid.item(2, 4).text() == "—"
        check.filter.setCurrentIndex(2)
        assert len(check.shown) == 8
        assert len({(d.side, d.seconds) for d in check.shown}) == 8
        check.grid.setCurrentCell(2, 0)
        assert not check.shown and not check.overlay.isEnabled()
        assert "No comparable stop" in check.message.text()
        check.filter.setCurrentIndex(1)
        assert check.shown and all(d.reasons for d in check.shown)
        check.close_button.click()
        from pid_tune.desktop.variation import Variation

        monkeypatch.setattr(Variation, "run_analysis", lambda view: opened.append(view))
        dialog.variation.click()
        view = opened.pop()
        view.show()
        view.worker.start()
        assert view.worker.wait(60000)
        app.processEvents()
        assert view.worker.result, view.worker.error
        assert view.sessions.rowCount() == 2
        assert [r.files for r in view.worker.result] == [1, 1, 1]
        assert "Common stops on this axis · 4" in view.message.text()
        assert view.summary.item(2, 1).text() == "21.37"
        assert view.summary.item(2, 2).text() == "17.42"
        assert "3.9477" in view.benchmark.result.text()
        assert "8 other files" in view.benchmark.result.text()
        assert not view.benchmark.minimum.isVisible()
        assert view.summary.item(2, 3).text() == view.summary.item(2, 4).text() == "—"
        view.mode.setCurrentIndex(1)
        assert view.summary.item(2, 2).text() == "15.06"
        assert "3.88" in view.benchmark.result.text()
        view.mode.setCurrentIndex(2)
        assert "No common stops" in view.message.text()
        assert view.benchmark.result.text() == "Insufficient data"
        assert view.summary.item(2, 2).text() == "—"
        view.close_button.click()
        dialog.summary.setCurrentCell(dialog.keys.index("rollPID.P"), 0)
        assert not dialog.gestures.isEnabled()
        dialog.details.setCurrentCell(1, 0)
        dialog.gestures.click()
        assert opened[0].worker.args[2] == ("roll",)
        dialog.close_button.click()
        assert not dialog.isVisible()


def test_benchmark_keeps_transient_minima_separate(app):
    from pid_tune.advisor.variation import AxisReview, summarize_files
    from pid_tune.analysis.trends import Summary
    from pid_tune.desktop.benchmark import Benchmark

    active = ("a", 0)
    paired = {active: Summary(4, (20, 20))}
    for i in range(8):
        paired[str(i), 0] = Summary(4, (20 - i, 20 - i))
    files, spreads = summarize_files(active, paired)
    roll = AxisReview("roll", files, paired, paired, spreads)
    pitch = AxisReview("pitch", files, paired, paired, spreads)
    widget = Benchmark(None)
    widget.select(roll, active, 0)
    assert widget.minimum.isVisible() and "percentage points" in widget.label.text()
    assert "Decrease to exceed · 6" in widget.result.text()
    widget.minimum.setValue(8)
    assert "Decrease to exceed · 8" in widget.result.text()
    widget.select(roll, active, 1)
    assert widget.minimum.value() == 0
    widget.minimum.setValue(20)
    assert "cannot be exceeded" in widget.result.text()
    widget.select(pitch, active, 0)
    assert widget.minimum.value() == 0
    widget.select(roll, active, 0)
    assert widget.minimum.value() == 8
    widget.close()

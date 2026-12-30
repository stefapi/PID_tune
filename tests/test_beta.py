"""Beta protocol and package checks. No simulated review counts as field evidence."""

import hashlib
import json
import tarfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def beta(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import qualify_beta

    return qualify_beta


def sheets(beta):
    time = list(range(0, 10000, 1000))
    blank = beta.review.template(
        "external", {"offset": 0, "free_flight_ranges": [(0, 5), (5, 10)]}, time
    )
    docs = []
    for reader in ("one", "two", "third"):
        doc = json.loads(json.dumps(blank))
        doc["reviewer"] = reader
        for s in doc["sections"]:
            s["reviewed"] = True
        doc["sections"][0]["events"] = [
            {
                "kind": "stop",
                "axis": "roll",
                "direction": 1,
                "regime": "low",
                "frame": 1,
            }
        ]
        docs.append(doc)
    return blank, time, docs


def test_reject_contamination_and_partial_reviews(beta):
    blank, time, docs = sheets(beta)
    lock = {"source": "code", "protocol": "v1", "development": {"original": "external"}}

    def plan():
        beta.prepare_plan(lock, blank, time, docs, "new", 1000, 0.8)

    with pytest.raises(ValueError, match="development"):
        plan()
    lock["development"].clear()
    docs[1]["reviewer"] = " ONE "
    with pytest.raises(ValueError, match="separate"):
        plan()
    docs[1]["reviewer"] = "two"
    docs[1]["sections"][1]["reviewed"] = False
    with pytest.raises(ValueError, match="incomplete"):
        plan()


def test_prespecified_scoring(beta, tmp_path, monkeypatch, capsys):
    lock = {"source": "code", "protocol": "v1", "development": {}}
    blank, time, docs = sheets(beta)
    session = {
        "index": 1,
        "offset": 0,
        "free_flight_ranges": [(0, 5), (5, 10)],
        "arrow": "dummy",
        "capabilities": {"clock_valid": True},
    }
    monkeypatch.setattr(
        beta,
        "Library",
        lambda cache: SimpleNamespace(
            close=lambda: None,
            import_file=lambda path: {"sha256": blank["sha256"], "sessions": [session]},
        ),
    )
    monkeypatch.setattr(beta, "Traces", lambda *_: SimpleNamespace(time=time))
    paths = [tmp_path / d["reviewer"] for d in docs]
    for path, doc in zip(paths, docs, strict=True):
        path.write_text(json.dumps(doc))
    args = SimpleNamespace(
        cache=tmp_path,
        command="plan",
        source="external",
        reviews=paths,
        session=1,
        held_out_machine="new",
        tolerance_us=1000,
        minimum_recall=0.8,
        plan=tmp_path / "plan.json",
    )
    beta.evaluate(args, lock)
    stamp = capsys.readouterr().out.strip()
    with pytest.raises(FileExistsError):
        beta.evaluate(args, lock)
    args.command = "score"
    args.plan_sha256 = "changed"
    with pytest.raises(ValueError, match="changed"):
        beta.evaluate(args, lock)
    args.plan_sha256 = stamp

    def event(i):
        return SimpleNamespace(
            kind="stop",
            axis="roll",
            anchor=i,
            at_us=time[i],
            direction=1,
            gas=SimpleNamespace(state="low"),
        )

    monkeypatch.setattr(
        beta.events,
        "analyze_session",
        lambda *_: beta.events.Timeline((event(2), event(6)), (), "ok"),
    )
    beta.evaluate(args, lock)
    result = json.loads(capsys.readouterr().out)["events"]
    stops = result["by_family"]["stop"]
    assert result["negative_sections"] == 1 and stops["false_positive"] == 1
    assert stops["precision"]["value"] == 0.5 and stops["recall"]["value"] == 1
    assert stops["precision"]["wilson95"][0] < 0.5 < stops["precision"]["wilson95"][1]
    assert result["by_family"]["reverse"]["precision"] is None
    paths[2].write_text(json.dumps(docs[2] | {"reviewer": "another"}))
    with pytest.raises(ValueError, match="changed"):
        beta.evaluate(args, lock)


def test_candidate_snapshot(beta, tmp_path, monkeypatch):
    path = tmp_path / "candidates.json"
    monkeypatch.setattr(beta, "LOCK", path)
    monkeypatch.setattr(beta, "corpus", list)
    snapshot = beta.manifest()
    beta.write_once(path, snapshot)
    assert beta.verify() == snapshot
    with pytest.raises(FileExistsError):
        beta.write_once(path, snapshot)
    monkeypatch.setattr(beta, "fingerprint", lambda _: "changed")
    with pytest.raises(ValueError, match="frozen"):
        beta.verify()


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_checked_package_only(beta, platform, tmp_path):
    import package_beta

    lock = {"version": beta.__version__, "source": "tested"}
    binary = tmp_path / ("PIDTune" if platform == "linux" else "PIDTune.exe")
    binary.write_bytes(b"test")
    receipt = {
        "platform": platform,
        "sha256": beta.digest(binary),
        "source": lock["source"],
    }
    stamp = tmp_path / (binary.name + ".build.json")
    stamp.write_text(json.dumps(receipt))
    with pytest.raises(ValueError):
        package_beta.package(tmp_path, platform, lock)
    stamp.write_text(json.dumps(receipt | {"smoke_frames": 256}))
    package = package_beta.package(tmp_path, platform, lock)
    assert Path(str(package) + ".sha256").read_text().split()[0] == beta.digest(package)
    if platform == "linux":
        with tarfile.open(package) as archive:
            files = {
                Path(p).name: archive.extractfile(p).read() for p in archive.getnames()
            }
    else:
        with zipfile.ZipFile(package) as archive:
            files = {Path(p).name: archive.read(p) for p in archive.namelist()}
    manifest = json.loads(files.pop("manifest.json"))
    assert set(files) == {binary.name, "LICENSE", "GUIDE.md", "candidates.json"}
    assert json.loads(files["candidates.json"]) == lock
    assert manifest["sha256"] == {
        name: hashlib.sha256(data).hexdigest() for name, data in files.items()
    }
    with pytest.raises(ValueError):
        package_beta.package(tmp_path, platform, lock | {"source": "changed"})
    binary.write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        package_beta.package(tmp_path, platform, lock)

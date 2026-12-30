"""Exercise installed Linux archives offline in fresh Bubblewrap roots, including beta migration."""

import argparse
import csv
import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from contextlib import closing
from pathlib import Path

from build_desktop import fingerprint

ROOT = Path(__file__).resolve().parents[1]
BETA = "1.0.0b1.dev5"
REVISION = "8d02870038446e9ed7a4dfaeceb18e05aaa759c1"
FLIGHT = ROOT / "data/blackbox/chirp/20250907_aosmini_00.bbl"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def install(work, version, lock):
    name = f"PIDTune-{version}-linux-x64"
    archive = ROOT / "dist" / (name + ".tar.gz")
    require(
        digest(archive) == Path(str(archive) + ".sha256").read_text().split()[0],
        "Archive modified",
    )
    with tarfile.open(archive) as tar:
        for member in tar:
            require(
                member.isfile() and Path(member.name).parent == Path(name),
                "Unexpected entry",
            )
        tar.extractall(work, filter="data")
    folder = work / name
    manifest = read(folder / "manifest.json")
    require(
        manifest["version"] == version
        and manifest["build"]["source"] == lock["source"],
        "Incompatible release snapshot",
    )
    for path in folder.iterdir():
        if path.name != "manifest.json":
            require(digest(path) == manifest["sha256"][path.name], "File modified")
    binary = folder / "PIDTune"
    require(
        digest(binary) == manifest["build"]["sha256"] and os.access(binary, os.X_OK),
        "Invalid executable",
    )
    return binary


def runtime():
    # Resolve system SONAMEs on the host. Never expose the host prefix, Qt or interpreter.
    from PySide6.QtCore import QLibraryInfo

    plugin = (
        Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))
        / "platforms/libqoffscreen.so"
    )
    paths = set()
    for line in subprocess.check_output(["ldd", plugin], text=True).splitlines():
        target = line.split("=>")[-1].strip().split()[0]
        if target.startswith(("/lib/", "/lib64/", "/usr/lib/")) and not Path(
            target
        ).name.startswith(("libQt", "libicu", "libpython", "libnode")):
            paths.add(Path(target))
    system = Path("/usr/lib/x86_64-linux-gnu")
    for name in (
        "libutil.so.1",
        "librt.so.1",
        "libresolv.so.2",
        "libnss_files.so.2",
        "liblzma.so.5",
        "libuuid.so.1",
    ):
        if (system / name).exists():
            paths.add(system / name)
    return sorted(paths)


def run(binary, work, libs, output=None):
    cmd = [
        "bwrap",
        "--unshare-all",
        "--new-session",
        "--die-with-parent",
        "--clearenv",
        "--tmpfs",
        "/tmp",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--dir",
        "/home/test",
        "--setenv",
        "HOME",
        "/home/test",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--setenv",
        "QT_QPA_PLATFORM",
        "offscreen",
        "--setenv",
        "PATH",
        "/usr/bin:/bin",
    ]
    for path in [
        *libs,
        Path("/etc/fonts"),
        Path("/usr/lib/locale/C.utf8"),
        Path("/usr/share/fontconfig"),
        Path("/usr/share/fonts/truetype/dejavu"),
    ]:
        cmd.extend(["--ro-bind", str(path), str(path)])
    cmd.extend(
        [
            "--ro-bind",
            str(binary.parent),
            "/opt/PIDTune",
            "--ro-bind",
            str(FLIGHT),
            "/input/Vol été.bbl",
            "--bind",
            str(work),
            "/work",
            "--chdir",
            "/work",
            "/opt/PIDTune/PIDTune",
            "--cache",
            "/work/cache",
        ]
    )
    cmd.extend(["--acceptance-dir", "/work/" + output] if output else ["--smoke-test"])
    subprocess.run([*cmd, "/input/Vol été.bbl"], check=True, timeout=120)


def seed_beta(work, cache, lock):
    # Populate the disposable fixture with the actual beta persistence code.
    archive = work / "source.tar"
    subprocess.run(
        [
            "git",
            "archive",
            "--format=tar",
            f"--output={archive}",
            REVISION,
            "src/pid_tune",
            "scripts/desktop_entry.py",
            "uv.lock",
            "pyproject.toml",
        ],
        cwd=ROOT,
        check=True,
    )
    source = work / "source"
    with tarfile.open(archive) as tar:
        tar.extractall(source, filter="data")
    require(fingerprint(source) == lock["source"], "Incompatible beta sources")
    sys.path.insert(0, str(source / "src"))
    from PySide6.QtCore import QSettings

    from pid_tune import __version__
    from pid_tune.advisor.verification import freeze
    from pid_tune.analysis import events
    from pid_tune.desktop.views import save_views, tracks
    from pid_tune.storage import annotations, checks, profiles

    require(__version__ == BETA, "Preparation code differs from the beta")
    with closing(sqlite3.connect(cache / "index.sqlite")) as db:
        sha, payload = db.execute(
            "SELECT source_sha256,report FROM sessions"
        ).fetchone()
    session = dict(json.loads(payload), file="Vol été.bbl", index=1, sha256=sha)
    drone = profiles.save(cache, profiles.Hardware("Migration AOS Mini", poles=12))
    profiles.associate(cache, profiles.live_flights(cache, [session])[0], drone)
    (flight,) = profiles.live_flights(cache, [session])
    timeline = events.analyze_session(cache, session)
    key = annotations.Identity.of(
        timeline.method, next(e for e in timeline.events if e.anchor == 460058)
    )
    annotations.save(
        cache, session, key, 0, annotations.Review(note="Contrôle avant migration")
    )
    checks.save(cache, freeze(cache, flight, "pid.stop", "roll", "rollPID.P", -1))
    settings = QSettings(str(cache / "explorer.ini"), QSettings.Format.IniFormat)
    require(
        save_views(settings, {"Modèle bêta": tracks(["gyroADC[0]", "setpoint[0]"])}),
        "Missing template",
    )
    return drone.uid, checks.records(cache)[0].uid


def verify_export(folder, version, sha):
    report = read(folder / "report.json")
    require(
        report["versions"]["core"] == version
        and report["status"] == "completed"
        and report["files"][0]["sha256"] == sha,
        "Invalid report",
    )
    with (folder / "samples.csv").open(encoding="utf-8", newline="") as stream:
        header, *rows = csv.reader(stream)
    require(
        len(rows) == 256
        and header[:2] == ["time [us]", "relative_time [us]"]
        and len(header) > 2,
        "Incomplete CSV",
    )
    start = int(rows[0][0])
    previous = start - 1
    for row in rows:
        t = int(row[0])
        require(
            len(row) == len(header) and t > previous and t - start == int(row[1]),
            "Inconsistent CSV clocks",
        )
        previous = t
    return read(folder / "result.json")


def snapshot(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], path.name)
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if path.name == "profiles.sqlite":
            # flights.log is regenerated from the current import, including cache paths.
            return version, [
                db.execute(query).fetchall()
                for query in (
                    "SELECT type,name,sql FROM sqlite_schema ORDER BY name",
                    "SELECT * FROM profiles ORDER BY uid",
                    "SELECT * FROM changes ORDER BY sha,offset,revision",
                    "SELECT sha,offset,uid,snapshot,correction,revision FROM flights ORDER BY sha,offset",
                )
            ]
        return version, tuple(db.iterdump())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("beta_snapshot", type=Path, help="Archived beta candidate JSON")
    parser.add_argument("rc_snapshot", type=Path, help="Archived RC2 candidate JSON")
    args = parser.parse_args()
    beta = read(args.beta_snapshot)
    rc = read(args.rc_snapshot)
    require(
        beta["version"] == BETA and rc["version"] == "1.0.0rc2",
        "Expected beta and RC2 snapshots",
    )
    version = rc["version"]
    sha = beta["development"][FLIGHT.name]
    require(digest(FLIGHT) == sha, "Source mismatch")
    libs = runtime()
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
        work = Path(directory)
        old = install(work, BETA, beta)
        binary = install(work, version, rc)
        base = work / "beta"
        base.mkdir()
        run(old, base, libs)
        uid, record = seed_beta(work, base / "cache", beta)
        summary = {
            "version": version,
            "beta": BETA,
            "archive_binary": digest(binary),
            "system": platform.platform(),
            "libraries": [p.name for p in libs],
            "runs": {},
        }
        for name in ("fresh", "migration"):
            dest = work / name
            dest.mkdir()
            migrated = name == "migration"
            if migrated:
                shutil.copytree(base / "cache", dest / "cache")
            for output in ("cold", "restart"):
                run(binary, dest, libs, output)
                result = verify_export(dest / output, version, sha)
                expected = {
                    "cached": output == "restart",
                    "frames": 507783,
                    "events": 64,
                    "rebounds": 3,
                    "first": "notches.rpm/roll",
                    "cards": 22,
                    "directions": 0,
                    "profile": uid if migrated else None,
                    "checks": [[record, 1]] if migrated else [],
                    "views": ["Modèle bêta"] if migrated else [],
                    "annotations": int(migrated),
                    "pins": [2, 20] if migrated else [],
                }
                require(result == expected, f"Mismatch {name}/{output} · {result}")
                if migrated:
                    for original in (
                        "annotations.sqlite",
                        "checks.sqlite",
                        "profiles.sqlite",
                    ):
                        require(
                            snapshot(base / "cache" / original)
                            == snapshot(dest / "cache" / original),
                            f"User data changed in {original}",
                        )
                summary["runs"][name + "/" + output] = {
                    k: v for k, v in result.items() if k not in ("profile", "checks")
                }
                if migrated:
                    summary["runs"][name + "/" + output].update(
                        profile_restored=True,
                        reference_revision=1,
                        user_data_verified=True,
                    )
        require(digest(FLIGHT) == sha, "Original modified")
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

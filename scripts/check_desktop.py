"""Start the packaged application outside the checkout on a short real log."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    dist = root / os.environ.get("PIDTUNE_DIST_DIR", "dist")
    binary = dist / ("PIDTune.exe" if sys.platform == "win32" else "PIDTune")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        flight = work / "Essai été.bbl"
        with (root / "data/blackbox/chirp/8.bbl").open("rb") as src:
            flight.write_bytes(src.read(15063) + b"E\xffEnd of log\x00")
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        if sys.platform == "linux":
            env.setdefault("QT_QPA_PLATFORM", "offscreen")
        for language in (
            "fr",
            "en",
            "de",
            "es",
            "pt-BR",
            "ru",
            "pl",
            "it",
            "zh-CN",
            "ja",
            "ko",
        ):
            subprocess.run(
                [
                    binary,
                    "--lang",
                    language,
                    "--smoke-test",
                    "--cache",
                    work / "cache",
                    flight,
                ],
                cwd=work,
                env=env,
                timeout=120,
                check=True,
            )
        with closing(sqlite3.connect(work / "cache/index.sqlite")) as db:
            (row,) = db.execute("SELECT report FROM sessions").fetchall()
        report = json.loads(row[0])
        if (
            report["frames"] != 256
            or report["damage"]
            or not (work / "cache" / report["arrow"]).is_file()
        ):
            raise RuntimeError("Unexpected result from packaged importer")
        stamp = binary.with_name(binary.name + ".build.json")
        if stamp.exists():
            receipt = json.loads(stamp.read_text(encoding="utf-8"))
            with binary.open("rb") as stream:
                if (
                    hashlib.file_digest(stream, "sha256").hexdigest()
                    != receipt["sha256"]
                ):
                    raise RuntimeError("Binary changed since build")
            receipt["smoke_frames"] = report["frames"]
            stamp.write_text(json.dumps(receipt), encoding="utf-8")
        print(
            f"{binary.name}: OK (FR, EN, DE, ES, PT-BR, RU, PL, IT, ZH-CN, JA, KO, 256 frames, offline guide, navigation, reimport, PID tracking, peak traces, Advisor evidence, contributions and short PID and noise window rejection)"
        )


if __name__ == "__main__":
    main()

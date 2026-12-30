"""Package a local desktop beta or RC after its smoke test."""

import argparse
import json
import tarfile
import tempfile
import zipfile
from pathlib import Path

from qualify_beta import ROOT, digest, lock_path, verify


def package(dist: Path, platform: str, locked: dict):
    version = locked["version"]
    guide = (
        "BETA.md"
        if "rc" not in version
        else "DEV.md"
        if ".dev" in version
        else "RC.md"
        if version == "1.0.0rc1"
        else "RC2.md"
    )
    windows = platform == "win32"
    binary = dist / ("PIDTune.exe" if windows else "PIDTune")
    receipt = json.loads(
        binary.with_name(binary.name + ".build.json").read_text(encoding="utf-8")
    )
    if (
        receipt.get("platform") != platform
        or receipt.get("source") != locked["source"]
        or receipt.get("smoke_frames") != 256
        or receipt.get("sha256") != digest(binary)
    ):
        raise ValueError("Binary differs from the tested build or frozen sources")
    name = f"PIDTune-{locked['version']}-{'windows' if windows else 'linux'}-x64"
    output = dist / (name + (".zip" if windows else ".tar.gz"))
    with tempfile.TemporaryDirectory(dir=dist) as directory:
        work = Path(directory)
        files = [
            binary,
            ROOT / "LICENSE",
            ROOT / "scripts/release" / guide,
            lock_path(version),
            ROOT / "scripts/release/beta-coverage.csv",
            *(
                [ROOT / "scripts/release/gains-10a.csv"]
                if guide in ("DEV.md", "RC2.md")
                else []
            ),
            *(
                [ROOT / "scripts/release/filters-10b.csv"]
                if "filter_audit" in locked
                else []
            ),
            *(
                [ROOT / "scripts/release/advanced-10c.csv"]
                if "advanced_audit" in locked
                else []
            ),
        ]
        manifest = work / "manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "product": "PID Tune",
                    "version": locked["version"],
                    "build": receipt,
                    "sha256": {p.name: digest(p) for p in files},
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        files.append(manifest)
        archive = work / output.name
        if windows:
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
                for p in files:
                    z.write(p, f"{name}/{p.name}")
        else:
            with tarfile.open(archive, "w:gz", compresslevel=5) as tar:
                for p in files:
                    tar.add(p, arcname=f"{name}/{p.name}", recursive=False)
        checksum = work / (output.name + ".sha256")
        checksum.write_text(
            f"{digest(archive)}  {archive.name}\n", encoding="ascii", newline="\n"
        )
        archive.replace(output)
        checksum.replace(dist / checksum.name)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=("linux", "win32"))
    args = parser.parse_args()
    print(package(ROOT / "dist", args.platform, verify()))

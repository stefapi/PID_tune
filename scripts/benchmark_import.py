"""Measure standalone pid_tune imports in fresh processes and caches (Linux)."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def measure(log: Path) -> dict:
    with tempfile.TemporaryDirectory() as cache, tempfile.TemporaryFile() as output:
        start = time.monotonic()
        command = [sys.executable, "-m", "pid_tune", "--cache", cache, str(log)]
        peak = 0
        with subprocess.Popen(command, stdout=output) as child:
            status = Path(f"/proc/{child.pid}/status")
            try:
                while child.poll() is None:
                    try:
                        for line in status.read_text().splitlines():
                            if line.startswith("VmRSS:"):
                                peak = max(peak, int(line.split()[1]))
                                break
                    except FileNotFoundError, ProcessLookupError:
                        break
                    time.sleep(0.01)
                code = child.wait()
            except KeyboardInterrupt:
                child.terminate()
                raise
        elapsed = time.monotonic() - start
        if code:
            raise SystemExit(code)
        output.seek(0)
        report = json.load(output)
        sessions = report["files"][0]["sessions"]
        return {
            "python": sys.version.split()[0],
            "source": log.name,
            "orangebox": report["versions"]["orangebox"],
            "elapsed_s": round(elapsed, 3),
            "sampled_peak_rss_mib": round(peak / 1024, 1),
            "frames": sum(s.get("frames", 0) for s in sessions),
            "sweeps": sum(len(s.get("chirp") or []) for s in sessions),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    if not Path("/proc/self/status").exists():
        parser.error("Linux /proc required for RSS sampling")
    print(json.dumps(measure(args.log.resolve()), indent=2))


if __name__ == "__main__":
    main()

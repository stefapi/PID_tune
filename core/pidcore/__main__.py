"""Read-only Blackbox import. One JSON report per batch."""

import argparse
import json
import logging
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from .importer import Library


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument(
        "--cache", type=Path, default=Path.home() / ".cache" / "pid-tune-core"
    )
    parser.add_argument("--decoder", type=Path, default=shutil.which("blackbox_decode"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--audit",
        action="store_true",
        default=None,
        help="compare all I/P frames (default for known 2019 decoder)",
    )
    mode.add_argument(
        "--quick",
        action="store_false",
        dest="audit",
        help="sample only, may lose frames with old decoders",
    )
    args = parser.parse_args()
    if not args.decoder:
        parser.error("blackbox_decode not found: pass --decoder PATH")
    logging.basicConfig(level=logging.ERROR)
    reports = []
    seen: set[str] = set()
    failed = False
    try:
        with closing(
            Library(args.cache, Path(args.decoder), audit=args.audit)
        ) as library:
            for path in args.files:
                try:
                    record = library.import_file(path, seen)
                    if not record.get("duplicate"):
                        seen.add(record["sha256"])
                        failed |= any(
                            s["status"] == "error" for s in record["sessions"]
                        )
                    reports.append(record)
                except (OSError, ValueError) as exc:
                    reports.append({"file": path.name, "error": str(exc)})
                    failed = True
            json.dump(
                {"versions": library.versions, "files": reports},
                sys.stdout,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )
            print()
    except (OSError, ValueError, subprocess.SubprocessError, sqlite3.Error) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        return 130
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())

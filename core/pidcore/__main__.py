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
    parser = argparse.ArgumentParser(prog="pidcore", description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument(
        "--cache", type=Path, default=Path.home() / ".cache" / "pid-tune-core"
    )
    parser.add_argument(
        "--decoder", type=Path, help="reference executable (implies --audit)"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--audit",
        action="store_true",
        default=None,
        help="compare all I/P frames against blackbox_decode",
    )
    mode.add_argument(
        "--quick",
        action="store_false",
        dest="audit",
        help="compare the first 512 Orangebox frames only",
    )
    args = parser.parse_args()
    if args.audit is not None and args.decoder is None:
        binary = shutil.which("blackbox_decode")
        if not binary:
            parser.error("comparison requires blackbox_decode: pass --decoder PATH")
        args.decoder = Path(binary)
    logging.basicConfig(level=logging.ERROR)
    reports = []
    seen: set[str] = set()
    failed = False
    try:
        with closing(Library(args.cache, args.decoder, audit=args.audit)) as library:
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

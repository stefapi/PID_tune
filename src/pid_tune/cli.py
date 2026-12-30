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

from . import i18n
from .importer import Library


def main() -> int:
    language = argparse.ArgumentParser(add_help=False)
    lang_option = language.add_argument(
        "--lang", choices=tuple(i18n.LANGUAGES), default="en"
    )
    i18n.select(language.parse_known_args()[0].lang)
    lang_option.help = i18n.text("Language")
    parser = argparse.ArgumentParser(
        prog="pid-tune",
        parents=[language],
        description=i18n.text(__doc__ or ""),
    )
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument(
        "--cache", type=Path, default=Path.home() / ".cache" / "pid-tune-core"
    )
    parser.add_argument(
        "--decoder",
        type=Path,
        help=i18n.text("reference executable (implies --audit)"),
    )
    parser.add_argument(
        "--progress",
        action="store_true",
        help=i18n.text("emit one JSON event per import phase on stderr"),
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--audit",
        action="store_true",
        default=None,
        help=i18n.text("compare all I/P frames against blackbox_decode"),
    )
    mode.add_argument(
        "--quick",
        action="store_false",
        dest="audit",
        help=i18n.text("compare the first 512 Orangebox frames only"),
    )
    parser.add_argument(
        "--advisor",
        action="store_true",
        help=i18n.text(
            "include experimental inspection cards for each decoded session"
        ),
    )
    parser.add_argument(
        "--yaw-objective",
        choices=("preserve", "progressive", "responsive"),
        help=i18n.text("optional pilot preference for --advisor"),
    )
    args = parser.parse_args()
    if args.yaw_objective and not args.advisor:
        parser.error(i18n.text("--yaw-objective requires --advisor"))
    if args.audit is not None and args.decoder is None:
        binary = shutil.which("blackbox_decode")
        if not binary:
            parser.error(
                i18n.text("comparison requires blackbox_decode: pass --decoder PATH")
            )
        args.decoder = Path(binary)
    logging.basicConfig(level=logging.ERROR)

    def emit(event: dict) -> None:
        print(json.dumps(event), file=sys.stderr, flush=True)

    try:
        with closing(Library(args.cache, args.decoder, audit=args.audit)) as library:
            report = library.import_batch(args.files, emit if args.progress else None)
        if args.advisor and report["status"] != "cancelled":
            from .advisor import analyze_session

            for record in report["files"]:
                for session in record.get("sessions", []):
                    if session.get("status") in ("decoded", "partial"):
                        source = dict(
                            session, file=record["file"], sha256=record["sha256"]
                        )
                        session["advisor"] = analyze_session(
                            args.cache, source, args.yaw_objective
                        )
        json.dump(report, sys.stdout, ensure_ascii=False, indent=2, allow_nan=False)
        print()
    except (OSError, ValueError, subprocess.SubprocessError, sqlite3.Error) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        return 130
    return {"completed": 0, "error": 1, "cancelled": 130}[report["status"]]

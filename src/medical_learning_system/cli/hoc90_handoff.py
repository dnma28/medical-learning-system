"""Read and export private H90/2 files. Each edit requires a new output file."""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from ..hoc90.handoff import VIETNAM, Assessment, Handoff, blank, load_snapshot, parse_json


def save_new(path: Path, state: Handoff) -> None:
    data = json.dumps(state.snapshot(), ensure_ascii=False, allow_nan=False, indent=2)
    if load_snapshot(data).snapshot() != state.snapshot():
        raise ValueError("lossy export")
    with open(path, "x", encoding="utf-8", opener=_private_open) as stream:
        stream.write(data + "\n")


def _private_open(path, flags):
    return os.open(path, flags, 0o600)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("start", "inspect", "resume", "pause", "ask", "hint", "record", "finish"):
        command = commands.add_parser(action)
        if action == "start":
            command.add_argument("--minutes", type=int, choices=(10, 25, 45, 90), default=25)
        else:
            command.add_argument("input", type=Path)
            command.add_argument("--previous", type=Path, help="Check for stale/conflicting data")
        if action != "inspect":
            command.add_argument("--out", type=Path, required=True, help="New private JSON path")
        if action in ("start", "ask"):
            command.add_argument("--lesson", required=True, help="Y01–Y42 or C01–C09")
        if action == "hint":
            command.add_argument("--reveals-solution", action="store_true")
    args = parser.parse_args(argv)
    now = datetime.now(VIETNAM)
    try:
        if args.action == "start":
            state = blank(args.minutes)
        else:
            state = load_snapshot(args.input.read_text(encoding="utf-8-sig"))
            if args.previous:
                state.check_against(load_snapshot(args.previous.read_text(encoding="utf-8-sig")))
        if args.action in ("start", "ask"):
            state = state.ask(now, args.lesson, sys.stdin.read().rstrip("\r\n"))
        elif args.action == "hint":
            state = state.hint(
                now, sys.stdin.read().strip(), reveals_solution=args.reveals_solution
            )
        elif args.action == "pause":
            state = state.change(now, status="PAUSED")
        elif args.action == "resume":
            pending = state.pending
            status = (
                ("FEEDBACK" if pending.stage == "feedback" else "ACTIVE") if pending else "IDLE"
            )
            state = state.change(now, status=status)
        elif args.action == "finish":
            state = state.finish_feedback(now)
        elif args.action == "record":
            state = state.record(now, Assessment.model_validate(parse_json(sys.stdin.read())))
        if args.action != "inspect":
            save_new(args.out, state)
        print(
            json.dumps(
                state.summary(now.date(), show_question=args.action == "resume"), ensure_ascii=False
            )
        )
        return 0
    except FileExistsError:
        print("Output exists. Keep both versions and use a new path.", file=sys.stderr)
    except (ValueError, OSError, RecursionError) as exc:
        # Validation errors can include private data. Never print input or tracebacks.
        print(
            f"Check snapshot, version, attempt and file permissions ({type(exc).__name__}).",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Find missing Choice request packets in a frozen context trial without references or scoring."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ._context_trial import resume
from ._local_output import write_new_private
from .choice_capture import PrivateArguments, require_raw_approval
from .context_prepare import add_source, trial_source


def main() -> int:
    parser = PrivateArguments(
        description=__doc__,
        allow_abbrev=False,
        epilog="Stdout reports counts and flags rank-only plans. Recorded failures count as replies.",
    )
    add_source(parser)
    for name, description in (
        ("plan", "original context plan JSONL"),
        ("replies", "recorded reply JSONL so far; may be empty"),
        ("receipt", "matching receipt from context_prepare"),
    ):
        parser.add_argument(f"--{name}", type=Path, action="append", required=True, metavar="FILE", help=description)
    parser.add_argument(
        "--missing",
        type=Path,
        action="append",
        default=[],
        metavar="NEWFILE",
        help="write missing raw packets as private JSONL (empty if complete); requires --allow-raw-text",
    )
    parser.add_argument("--allow-raw-text", action="count", default=0, help="approve writing raw text to --missing")
    args = parser.parse_args()
    adapter, export = trial_source(parser, args)
    inputs = (args.plan, args.replies, args.receipt)
    if any(len(paths) != 1 for paths in inputs) or len(args.missing) > 1:
        parser.error("repeated argument")
    if args.allow_raw_text != len(args.missing):
        parser.error("provide --missing and --allow-raw-text together")

    try:
        report, packets = resume(export, args.plan[0], args.replies[0], receipt=args.receipt[0], adapter=adapter)
        output = json.dumps(report, indent=2, allow_nan=False)
        if args.missing:
            require_raw_approval(args.allow_raw_text == 1)
            write_new_private(args.missing[0], packets)
    except (OSError, ValueError, RuntimeError):
        print("jev-context-resume: invalid inputs or could not create a new private output", file=sys.stderr)
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

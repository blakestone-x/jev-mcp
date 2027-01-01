"""Prepare a neutral/prior Choice trial offline, without references or replies."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ._context_trial import encode_packets, prepare
from ._local_output import write_new_private
from .choice_capture import PrivateArguments, require_raw_approval


def main() -> int:
    parser = PrivateArguments(
        description=__doc__,
        allow_abbrev=False,
        epilog="Only the receipt goes to stdout. Keep it for context_trial --receipt.",
    )
    parser.add_argument(
        "--moonshine", type=Path, action="append", required=True, metavar="FILE", help="Moonshine complete-beam JSONL"
    )
    parser.add_argument(
        "--plan",
        type=Path,
        action="append",
        required=True,
        metavar="FILE",
        help='JSONL: prior_context plus integer acoustic_scores or "guard_mode":"rank_only" throughout',
    )
    parser.add_argument(
        "--requests",
        type=Path,
        action="append",
        default=[],
        metavar="NEWFILE",
        help="save both arms' raw request packets as private JSONL; requires --allow-raw-text",
    )
    parser.add_argument("--allow-raw-text", action="count", default=0, help="approve writing raw text to --requests")
    args = parser.parse_args()
    if len(args.moonshine) != 1 or len(args.plan) != 1 or len(args.requests) > 1:
        parser.error("repeated argument")
    if args.allow_raw_text != len(args.requests):
        parser.error("provide --requests and --allow-raw-text together")

    try:
        receipt, packets = prepare(args.moonshine[0], args.plan[0])
        output = json.dumps(receipt, indent=2, allow_nan=False)
        if args.requests:
            require_raw_approval(args.allow_raw_text == 1)
            write_new_private(args.requests[0], encode_packets(packets))
    except (OSError, ValueError, RuntimeError):
        print("jev-context-prepare: invalid inputs or could not create a new private output", file=sys.stderr)
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

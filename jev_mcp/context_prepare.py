"""Prepare a neutral/prior Choice trial offline, without references or replies."""

from __future__ import annotations

import json
import sys
from argparse import Namespace
from pathlib import Path

from ._context_trial import encode_packets, prepare
from ._local_output import write_new_private
from .choice_capture import PrivateArguments, require_raw_approval
from .glossary_eval import Adapter


def add_source(parser: PrivateArguments) -> None:
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--moonshine", type=Path, action="append", default=[], metavar="FILE",
                        help="Moonshine complete-beam JSONL")
    source.add_argument("--nemo", type=Path, action="append", default=[], metavar="FILE",
                        help="NeMo beam JSONL; singletons keep rank 1 without a request")


def trial_source(parser: PrivateArguments, args: Namespace) -> tuple[Adapter, Path]:
    paths = args.nemo or args.moonshine
    if len(paths) != 1:
        parser.error("repeated source")
    return ("nemo" if args.nemo else "moonshine"), paths[0]


def main() -> int:
    parser = PrivateArguments(
        description=__doc__,
        allow_abbrev=False,
        epilog="Only the receipt goes to stdout. Keep it for context_trial --receipt.",
    )
    add_source(parser)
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
    adapter, export = trial_source(parser, args)
    if len(args.plan) != 1 or len(args.requests) > 1:
        parser.error("repeated argument")
    if args.allow_raw_text != len(args.requests):
        parser.error("provide --requests and --allow-raw-text together")

    try:
        receipt, packets = prepare(export, args.plan[0], adapter=adapter)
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

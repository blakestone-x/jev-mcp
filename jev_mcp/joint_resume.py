"""Check saved joint Choice replies offline without references or provider calls."""

import json
import sys
from pathlib import Path

from ._joint_choice import plan
from ._joint_resume import collect
from ._local_output import write_new_private
from .choice_capture import PrivateArguments, require_raw_approval
from .joint_choice import encode_packets


def main() -> int:
    parser = PrivateArguments(
        description=__doc__, allow_abbrev=False,
        epilog="Exit 0 when complete, 1 while replies are pending, 2 on error. Only counts go to stdout.",
    )
    for name, description in (
        ("moonshine", "saved Moonshine complete-beam JSONL"),
        ("nemo", "saved NeMo beam JSONL"),
        ("context", "local context JSONL for the same clips"),
        ("part", "saved joint_choice reply JSONL; repeat for additional parts"),
    ):
        parser.add_argument(f"--{name}", type=Path, action="append", required=True, metavar="FILE", help=description)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--requests", type=Path, action="append", default=[], metavar="NEWFILE",
                        help="write only pending requests; no file if complete")
    output.add_argument("--combined", type=Path, action="append", default=[], metavar="NEWFILE",
                        help="write validated replies for joint_choice --replies; no file if pending")
    parser.add_argument("--allow-raw-text", action="count", default=0,
                        help="required only when specifying --requests or --combined")
    args = parser.parse_args()
    if any(len(values) > 1 for values in (args.moonshine, args.nemo, args.context, args.requests, args.combined)):
        parser.error("only --part can be repeated")
    if args.allow_raw_text != len(args.requests) + len(args.combined):
        parser.error("raw text approval and output must be supplied together")

    try:
        clips = plan(args.moonshine[0], args.nemo[0], args.context[0])
        combined, pending = collect(clips, args.part)
        if args.requests or args.combined:
            require_raw_approval(args.allow_raw_text == 1)
        if args.requests and pending:
            write_new_private(args.requests[0], encode_packets(pending))
        elif args.combined and not pending:
            write_new_private(args.combined[0], combined)
    except (OSError, ValueError, RuntimeError):
        print("jev-joint-resume: invalid inputs or could not create a new private output", file=sys.stderr)
        return 2
    print(json.dumps({"clips": len(clips), "completed": len(clips) - len(pending), "pending": len(pending)}))
    return int(bool(pending))


if __name__ == "__main__":
    raise SystemExit(main())

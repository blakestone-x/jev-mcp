"""Compare recorded Choices with and without prior context on the same saved Moonshine candidates."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import _context_trial
from .choice_capture import PrivateArguments


def main() -> int:
    parser = PrivateArguments(
        description=__doc__,
        allow_abbrev=False,
        epilog="Offline aggregate JSON only. Both arms fall back to rank 1 on non-picks, keeping every case.",
    )
    for name, description in (
        ("moonshine", "saved Moonshine complete-beam JSONL"),
        ("plan", "JSONL with predeclared prior_context and integer acoustic_scores for each case"),
        ("references", "reviewed reference JSONL for the same cases"),
    ):
        parser.add_argument(f"--{name}", type=Path, action="append", required=True, metavar="FILE", help=description)
    recorded = parser.add_argument_group("recorded inputs: --neutral and --prior, or --replies and --receipt")
    for name, description in (
        ("neutral", 'completed-case manifest using the fixed context "No prior context."'),
        ("prior", "completed-case manifest using each planned prior_context"),
        ("replies", "paired reply JSONL instead of the two manifests; requires --receipt"),
        ("receipt", "matching receipt from context_prepare; optional with the two manifests"),
    ):
        recorded.add_argument(f"--{name}", type=Path, action="append", default=[], metavar="FILE", help=description)
    args = parser.parse_args()
    if any(len(paths) > 1 for paths in vars(args).values()):
        parser.error("repeated argument")
    if args.replies:
        if args.neutral or args.prior or not args.receipt:
            parser.error("replies require a receipt and no manifests")
    elif not args.neutral or not args.prior:
        parser.error("both manifests are required without replies")

    inputs = (args.moonshine[0], args.plan[0], args.references[0])
    try:
        if args.replies:
            report = _context_trial.compare_replies(*inputs, args.replies[0], receipt=args.receipt[0])
        else:
            report = _context_trial.compare(
                *inputs, args.neutral[0], args.prior[0], receipt=args.receipt[0] if args.receipt else None
            )
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError):
        print("jev-context-trial: invalid input or mismatched trial cases", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

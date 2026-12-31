"""Compare recorded Choices with and without prior context on the same saved Moonshine candidates."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ._context_trial import compare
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
        ("neutral", 'completed-case manifest using the fixed context "No prior context."'),
        ("prior", "completed-case manifest using each planned prior_context"),
    ):
        parser.add_argument(f"--{name}", type=Path, action="append", required=True, metavar="FILE", help=description)
    parser.add_argument(
        "--receipt",
        type=Path,
        action="append",
        default=[],
        metavar="FILE",
        help="require a matching receipt from context_prepare",
    )
    args = parser.parse_args()
    inputs = (args.moonshine, args.plan, args.references, args.neutral, args.prior)
    if any(len(paths) != 1 for paths in inputs) or len(args.receipt) > 1:
        parser.error("repeated argument")

    try:
        report = compare(
            args.moonshine[0],
            args.plan[0],
            args.references[0],
            args.neutral[0],
            args.prior[0],
            receipt=args.receipt[0] if args.receipt else None,
        )
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError):
        print("jev-context-trial: invalid input or mismatched trial cases", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

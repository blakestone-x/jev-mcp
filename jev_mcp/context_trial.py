"""Compare recorded Choices with and without prior context on the same saved candidates."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import _context_trial
from .choice_capture import PrivateArguments
from .context_prepare import add_source, trial_source


def main() -> int:
    parser = PrivateArguments(
        description=__doc__,
        allow_abbrev=False,
        epilog="Offline aggregate JSON by default. Both arms fall back to rank 1 on non-picks, keeping every case.",
    )
    add_source(parser)
    for name, description in (
        ("plan", 'JSONL: prior_context plus integer acoustic_scores or "guard_mode":"rank_only" throughout'),
        ("references", "reviewed reference JSONL for the same cases"),
    ):
        parser.add_argument(f"--{name}", type=Path, action="append", required=True, metavar="FILE", help=description)
    recorded = parser.add_argument_group("recorded inputs: --neutral and --prior, or --replies and --receipt")
    for name, description in (
        ("neutral", 'completed-case manifest using the fixed context "No prior context."'),
        ("prior", "completed-case manifest using each planned prior_context"),
        ("replies", "paired reply JSONL instead of the two manifests; requires --receipt"),
        ("receipt", "context_prepare receipt; required for --replies, rank-only plans or any NeMo trial"),
    ):
        recorded.add_argument(f"--{name}", type=Path, action="append", default=[], metavar="FILE", help=description)
    review = parser.add_argument_group("optional paired review before fallback (no singletons)")
    for side in ("left", "right"):
        review.add_argument(f"--{side}", type=Path, action="append", default=[], metavar="FILE",
                            help="completed Choice review packet; supply both --left and --right")
    parser.add_argument("--html", action="append_const", const=True, default=[],
                        help="print a self-contained UTF-8 HTML report instead of JSON")
    args = parser.parse_args()
    adapter, export = trial_source(parser, args)
    if any(len(paths) > 1 for paths in vars(args).values()):
        parser.error("repeated argument")
    if bool(args.left) != bool(args.right):
        parser.error("reviews require both packets")
    reviews = (args.left[0], args.right[0]) if args.left else None
    if args.replies:
        if args.neutral or args.prior or not args.receipt:
            parser.error("replies require a receipt and no manifests")
    elif not args.neutral or not args.prior:
        parser.error("both manifests are required without replies")

    inputs = (export, args.plan[0], args.references[0])
    try:
        if args.replies:
            report = _context_trial.compare_replies(
                *inputs, args.replies[0], receipt=args.receipt[0], reviews=reviews, adapter=adapter,
            )
        else:
            report = _context_trial.compare(
                *inputs, args.neutral[0], args.prior[0], receipt=args.receipt[0] if args.receipt else None,
                reviews=reviews, adapter=adapter,
            )
        if args.html:
            from ._context_html import render

            sys.stdout.buffer.write(render(report).encode("utf-8"))
        else:
            print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError):
        print("jev-context-trial: invalid input or mismatched trial cases", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

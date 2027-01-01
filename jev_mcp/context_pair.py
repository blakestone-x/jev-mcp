"""Compare recorded rank-only context trials for NeMo and Moonshine on one preflight cohort."""

import json
import sys
from pathlib import Path
from typing import cast

from ._context_pair import compare
from ._local_output import write_new_private
from .choice_capture import PrivateArguments


def _has_failures(report: dict[str, object]) -> bool:
    for name in ("nemo", "moonshine"):
        trial = cast(dict[str, dict[str, dict[str, int]]], report[name])
        for arm in ("neutral", "prior"):
            coverage = trial[arm]["coverage"]
            if coverage["completed_application_failure"] or coverage["legacy_no_usable_reply"]:
                return True
    return False


def main() -> int:
    parser = PrivateArguments(
        description=__doc__, allow_abbrev=False,
        epilog="Offline replay only. Neither decoder nor a Choice provider runs.",
    )
    parser.add_argument("--root", required=True, type=Path, action="append", metavar="DIR",
                        help="paired WAV directories, references, plan, exports, receipts and replies")
    parser.add_argument("--preflight", required=True, type=Path, action="append", metavar="PATH",
                        help="original paired input preflight receipt")
    parser.add_argument("--matched", action="count", default=0,
                        help="show paired context effects and decoder head-to-head counts on the same clips")
    parser.add_argument("--require-complete", action="count", default=0,
                        help="reject failed or unusable replies; abstentions and singletons are allowed")
    parser.add_argument("--html", action="count", default=0, help="render a self-contained HTML report instead of JSON")
    parser.add_argument("--output", type=Path, action="append", default=[], metavar="NEW_PATH",
                        help="save UTF-8 output to a new local file instead of stdout")
    args = parser.parse_args()
    if max(args.html, args.matched, args.require_complete, len(args.root), len(args.preflight), len(args.output)) > 1:
        parser.error("repeated argument")

    try:
        report = compare(args.root[0], args.preflight[0], matched=bool(args.matched))
        if args.require_complete and _has_failures(report):
            print("jev-context-pair: failed or unusable replies", file=sys.stderr)
            return 2
        if args.html:
            from ._context_pair_html import render

            text = render(report)
        else:
            text = json.dumps(report, indent=2, allow_nan=False) + "\n"
        payload = text.encode("utf-8")
    except (OSError, ValueError, RuntimeError):
        print("jev-context-pair: invalid paired trial inputs or mismatched preflight", file=sys.stderr)
        return 2

    try:
        if args.output:
            write_new_private(args.output[0], payload)
        else:
            sys.stdout.buffer.write(payload)
    except (OSError, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else "could not write report"
        print(f"jev-context-pair: {detail}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

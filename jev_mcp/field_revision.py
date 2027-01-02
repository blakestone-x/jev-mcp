"""Audit saved field choices before and after a correction offline. No provider is called."""

import json
import sys
from pathlib import Path

from ._field_io import read_object, read_recordings
from ._field_revision import evaluate_revision
from ._field_support import build_request
from .choice_capture import PrivateArguments


def main() -> int:
    parser = PrivateArguments(
        description=__doc__, allow_abbrev=False,
        usage="%(prog)s BEFORE_CASE AFTER_CASE (--captures FIRST SECOND | "
              "--recorded ARGS RESULT --recorded ARGS RESULT)",
        epilog="Each file must be a UTF-8 JSON object of at most 256 KiB. Exit 0 on pass, 1 on failure, 2 on error.",
    )
    parser.add_argument("before", type=Path, metavar="BEFORE_CASE", help="initial reviewed case")
    parser.add_argument("after", type=Path, metavar="AFTER_CASE", help="revised case")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--captures", type=Path, nargs=2, action="append", default=[], metavar=("FIRST", "SECOND"),
                      help="two saved field captures in before/after order")
    mode.add_argument("--recorded", type=Path, nargs=2, action="append", default=[], metavar=("ARGS", "RESULT"),
                      help="supply twice in either order, using distinct result files")
    args = parser.parse_args()
    if len(args.captures) > 1 or (args.recorded and len(args.recorded) != 2):
        parser.error("expected one capture pair or two recordings")

    try:
        before = read_object(args.before, "before case")
        after = read_object(args.after, "after case")
        if args.recorded:
            captures = read_recordings({"before": build_request(before), "after": build_request(after)}, args.recorded)
            first, second = captures["before"], captures["after"]
        else:
            left, right = args.captures[0]
            first = read_object(left, "first capture")
            second = read_object(right, "second capture")
        report = evaluate_revision(before, after, first, second)
        payload = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        sys.stdout.buffer.write(payload.encode("utf-8"))
    except (OSError, ValueError):
        print("jev-field-revision: invalid, unreadable or mismatched inputs", file=sys.stderr)
        return 2
    return int(report["passed"] is not True)


if __name__ == "__main__":
    raise SystemExit(main())

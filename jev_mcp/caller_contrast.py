"""Prepare one caller scenario or check five saved captures offline. No provider is called."""

import json
import sys
from pathlib import Path

from ._caller_contrast import build_requests, evaluate
from ._field_io import read_object, read_recordings
from .choice_capture import PrivateArguments


def main() -> int:
    parser = PrivateArguments(
        description=__doc__, allow_abbrev=False,
        usage="%(prog)s CASE (--request SCENARIO --allow-raw-text | --captures FILE | "
              "--recorded ARGS_FILE RESULT_FILE ...)",
        epilog="Each input must be a UTF-8 JSON object of at most 256 KiB.",
    )
    parser.add_argument("case", type=Path, metavar="CASE", help="local caller contrast case JSON")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--request", action="append", default=[],
                      choices=("prompt_only", "yes", "no", "yes_to_no", "no_to_yes"),
                      help="print one private jev_ask request; requires --allow-raw-text")
    mode.add_argument("--captures", action="append", default=[], type=Path, metavar="FILE",
                      help="print a JSON report and exit 1 if the contrast fails")
    mode.add_argument("--recorded", type=Path, nargs=2, action="append", default=[],
                      metavar=("ARGS_FILE", "RESULT_FILE"), help="repeat five times with distinct result files")
    parser.add_argument("--allow-raw-text", action="count", default=0,
                        help="approve unredacted text on stdout for --request only")
    args = parser.parse_args()
    if args.recorded and len(args.recorded) != 5:
        parser.error("expected five recorded pairs")
    if len(args.request) > 1 or len(args.captures) > 1 or args.allow_raw_text != len(args.request):
        parser.error("repeated option or invalid raw text approval")

    error = "invalid or unreadable case"
    status = 0
    try:
        case = read_object(args.case, "case")
        requests = build_requests(case)
        if args.request:
            result = requests[args.request[0]]
        else:
            error = "invalid, unreadable or mismatched captures"
            captures = (read_recordings(requests, args.recorded) if args.recorded
                        else read_object(args.captures[0], "captures"))
            report = evaluate(case, captures)
            status = int(report["passed"] is not True)
            result = report
        error = "could not write JSON output"
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        sys.stdout.buffer.write(payload.encode("utf-8"))
    except (OSError, ValueError):
        print(f"jev-caller-contrast: {error}", file=sys.stderr)
        return 2
    return status


if __name__ == "__main__":
    raise SystemExit(main())

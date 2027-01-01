"""Prepare one caller scenario or check five saved captures offline. No provider is called."""

import json
import sys
from pathlib import Path

from ._caller_contrast import build_requests, evaluate
from ._rank_baseline import MAX_BYTES
from .choice_capture import PrivateArguments, parse_document, read_capture_input


def _read(path: Path, label: str) -> dict[str, object]:
    raw = read_capture_input(path, label, limit=MAX_BYTES)
    return parse_document(raw, label, limit=MAX_BYTES)


def main() -> int:
    parser = PrivateArguments(
        description=__doc__, allow_abbrev=False,
        usage="%(prog)s CASE (--request SCENARIO --allow-raw-text | --captures FILE)",
        epilog="Each input must be a UTF-8 JSON object of at most 256 KiB.",
    )
    parser.add_argument("case", type=Path, metavar="CASE", help="local caller contrast case JSON")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--request", action="append", default=[],
                      choices=("prompt_only", "yes", "no", "yes_to_no", "no_to_yes"),
                      help="print one private jev_ask request; requires --allow-raw-text")
    mode.add_argument("--captures", action="append", default=[], type=Path, metavar="FILE",
                      help="print a JSON report and exit 1 if the contrast fails")
    parser.add_argument("--allow-raw-text", action="count", default=0,
                        help="approve unredacted text on stdout for --request only")
    args = parser.parse_args()
    if len(args.request) + len(args.captures) != 1 or args.allow_raw_text != len(args.request):
        parser.error("repeated option or invalid raw text approval")

    error = "invalid or unreadable case"
    status = 0
    try:
        case = _read(args.case, "case")
        requests = build_requests(case)
        if args.request:
            result = requests[args.request[0]]
        else:
            error = "invalid, unreadable or mismatched captures"
            report = evaluate(case, _read(args.captures[0], "captures"))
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

"""Prepare a private field request or audit a saved capture offline. No provider is called."""

import json
import sys
from pathlib import Path
from typing import cast

from ._field_support import build_request, evaluate
from ._rank_baseline import MAX_BYTES
from .choice_capture import PrivateArguments, parse_document, read_capture_input


def _read(path: Path, label: str) -> dict[str, object]:
    raw = read_capture_input(path, label, limit=MAX_BYTES)
    return parse_document(raw, label, limit=MAX_BYTES)


def main() -> int:
    parser = PrivateArguments(
        description=__doc__, allow_abbrev=False,
        usage="%(prog)s CASE (--request --allow-raw-text | --capture CAPTURE [--fail-unsupported])",
        epilog="Each input must be a UTF-8 JSON object of at most 256 KiB.",
    )
    parser.add_argument("case", type=Path, metavar="CASE", help="local field support case JSON")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--request", action="count", default=0,
                      help="print private jev_ask arguments; requires --allow-raw-text")
    mode.add_argument("--capture", type=Path, action="append", default=[], metavar="CAPTURE",
                      help="audit a saved capture and print the JSON report")
    parser.add_argument("--allow-raw-text", action="count", default=0,
                        help="approve unredacted text on stdout for --request only")
    parser.add_argument("--fail-unsupported", action="count", default=0,
                        help="with --capture, exit 1 after reporting any unsupported fills")
    args = parser.parse_args()
    if max(args.request, len(args.capture), args.allow_raw_text, args.fail_unsupported) > 1:
        parser.error("repeated argument")
    if args.request != args.allow_raw_text or (args.request and args.fail_unsupported):
        parser.error("invalid mode")

    error = "invalid or unreadable case"
    try:
        case = _read(args.case, "case")
        result = build_request(case)
        if args.capture:
            error = "invalid, unreadable or mismatched capture"
            result = evaluate(case, _read(args.capture[0], "capture"))
        error = "could not write JSON output"
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        sys.stdout.buffer.write(payload.encode("utf-8"))
    except (OSError, ValueError):
        print(f"jev-field-support: {error}", file=sys.stderr)
        return 2
    if args.fail_unsupported:
        totals = cast(dict[str, int], result["totals"])
        return int(totals["unsupported_fills"] > 0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

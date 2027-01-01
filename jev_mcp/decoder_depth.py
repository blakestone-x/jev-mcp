"""Compare oracle edits at each saved NeMo and Moonshine depth on one reference cohort."""

import json
import sys
from pathlib import Path

from ._depth_curve import depth_curve
from ._local_output import write_new_private
from .choice_capture import PrivateArguments


def main() -> int:
    parser = PrivateArguments(
        description=__doc__, allow_abbrev=False,
        epilog="Short lists keep all available candidates. This does not rerun either decoder.",
    )
    for name, description in (
        ("nemo", "saved NeMo beam manifest JSONL"),
        ("moonshine", "saved complete-beam Moonshine export JSONL"),
        ("references", "one shared, reviewed reference JSONL"),
    ):
        parser.add_argument(f"--{name}", required=True, type=Path, action="append", metavar="FILE", help=description)
    parser.add_argument("--html", action="count", default=0, help="render a self-contained HTML report instead of JSON")
    parser.add_argument("--output", type=Path, action="append", default=[], metavar="NEW_PATH",
                        help="save UTF-8 output to a new local file instead of stdout")
    args = parser.parse_args()
    if args.html > 1 or any(len(paths) > 1 for paths in (args.nemo, args.moonshine, args.references, args.output)):
        parser.error("repeated argument")

    try:
        report = depth_curve(args.nemo[0], args.moonshine[0], args.references[0])
        if args.html:
            from ._depth_html import render

            text = render(report)
        else:
            text = json.dumps(report, indent=2, allow_nan=False) + "\n"
        payload = text.encode("utf-8")
        if args.output:
            write_new_private(args.output[0], payload)
        else:
            sys.stdout.buffer.write(payload)
    except (OSError, ValueError, RuntimeError) as exc:
        # Only the parsers and private writer supply user-facing diagnostics.
        detail = str(exc) if type(exc) is ValueError else "could not read inputs or write report"
        print(f"jev-decoder-depth: {detail}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

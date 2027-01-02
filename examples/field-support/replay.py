"""Render the fictional field and caller audits as one offline HTML page."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from jev_mcp._local_output import write_new_private
from jev_mcp.choice_capture import PrivateArguments


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, action="append", default=[], metavar="NEW_PATH",
                        help="save HTML to a new file instead of stdout")
    args = parser.parse_args()
    if len(args.output) > 1:
        parser.error("repeated --output")

    try:
        from replay_data import build
        from replay_view import render

        page = render(build()).encode("utf-8")
    except (ImportError, OSError, ValueError, TypeError, LookupError, RuntimeError, ArithmeticError):
        print("Could not replay the fictional field audits.", file=sys.stderr)
        return 2
    try:
        if args.output:
            write_new_private(args.output[0], page)
        else:
            sys.stdout.buffer.write(page)
    except ValueError as exc:
        print(f"Could not save replay: {exc}", file=sys.stderr)
        return 2
    except OSError:
        print("Could not write replay.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

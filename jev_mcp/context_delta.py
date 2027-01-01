"""Export paired prior-context outcomes after top-1 fallback for Decision Delta."""

import sys
from pathlib import Path

from ._context_pair import exact_pairs
from ._local_output import write_new_private
from .choice_capture import PrivateArguments


def main() -> int:
    parser = PrivateArguments(
        description=__doc__, allow_abbrev=False,
        epilog="Offline replay only. Keep the JSONL private: case IDs can link back to the original clips.",
    )
    parser.add_argument("--root", required=True, action="append", type=Path, metavar="BUNDLE",
                        help="context_pair bundle including baseline replies")
    parser.add_argument("--preflight", required=True, action="append", type=Path, metavar="PATH",
                        help="original paired input preflight receipt")
    parser.add_argument("--candidate", required=True, action="append", type=Path, metavar="DIR",
                        help="replacement nemo-replies.jsonl and moonshine-replies.jsonl; "
                             "reusing the same reply files is rejected")
    parser.add_argument("--edit-counts", action="count", default=0,
                        help="label each clip per decoder with its word edit count as a decimal string "
                             "instead of exact/inexact")
    parser.add_argument("--allow-case-ids", required=True, action="count",
                        help="allow linkable case IDs in the export")
    parser.add_argument("--output", required=True, action="append", type=Path, metavar="NEW_PATH",
                        help="write paired JSONL to a new file in a private directory; never overwrite")
    args = parser.parse_args()
    if args.allow_case_ids != 1 or args.edit_counts > 1 or any(len(paths) != 1 for paths in (
        args.root, args.preflight, args.candidate, args.output,
    )):
        parser.error("repeated argument")

    try:
        payload = exact_pairs(args.root[0], args.preflight[0], args.candidate[0], edit_counts=bool(args.edit_counts))
    except (OSError, ValueError, RuntimeError):
        print("jev-context-delta: invalid paired inputs, replies or preflight", file=sys.stderr)
        return 2
    try:
        write_new_private(args.output[0], payload)
    except ValueError as exc:
        print(f"jev-context-delta: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

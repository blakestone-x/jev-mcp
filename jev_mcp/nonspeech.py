"""Compare saved NeMo top-1 text on reviewed nonspeech clips. Valid comparisons exit zero, even with regressions."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ._nonspeech import compare
from .choice_capture import PrivateArguments


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--reviewed-nonspeech",
        type=Path,
        action="append",
        required=True,
        help="independently reviewed JSON array of nonspeech clip IDs",
    )
    parser.add_argument(
        "--reviewed-audio",
        type=Path,
        action="append",
        default=[],
        metavar="DIR",
        help="verify audio.jsonl, reviewed WAV files and both exports' file and digest declarations",
    )
    for arm in ("baseline", "candidate"):
        parser.add_argument(f"--{arm}", type=Path, action="append", required=True, help="saved NeMo beam JSONL")
    parser.add_argument(
        "--decision-delta-pair",
        action="count",
        default=0,
        help="emit clip IDs and paired quiet/text labels as JSONL instead of counts",
    )
    args = parser.parse_args()
    paths = (args.reviewed_nonspeech, args.baseline, args.candidate)
    if any(len(values) != 1 for values in paths) or len(args.reviewed_audio) > 1 or args.decision_delta_pair > 1:
        parser.error("repeated argument")

    try:
        report, pairs = compare(
            args.reviewed_nonspeech[0],
            args.baseline[0],
            args.candidate[0],
            reviewed_audio=args.reviewed_audio[0] if args.reviewed_audio else None,
        )
        if args.decision_delta_pair:
            output = "".join(json.dumps(row, allow_nan=False) + "\n" for row in pairs)
        else:
            output = json.dumps(report, indent=2, allow_nan=False) + "\n"
    except (OSError, ValueError, RuntimeError):
        print("jev-nonspeech: invalid input or mismatched clip inventory", file=sys.stderr)
        return 2
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

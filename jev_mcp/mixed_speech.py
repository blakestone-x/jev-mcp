"""Compare NeMo top picks on speech and nonspeech separately. Valid comparisons exit zero, even with regressions."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ._nonspeech import compare_mixed
from .choice_capture import PrivateArguments


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    for flag, description in (
        ("reviewed-nonspeech", "independently reviewed JSON array of nonspeech clip IDs"),
        ("references", "speech-only JSONL with utterance_id and reference"),
        ("baseline", "saved baseline NeMo beam JSONL covering both groups"),
        ("candidate", "saved candidate NeMo beam JSONL covering both groups"),
    ):
        parser.add_argument(f"--{flag}", type=Path, action="append", required=True, help=description)
    parser.add_argument(
        "--reviewed-audio",
        type=Path,
        action="append",
        default=[],
        metavar="DIR",
        help="verify audio.jsonl, WAV files and both exports' declarations across both groups",
    )
    parser.add_argument(
        "--speech-windows",
        type=Path,
        action="append",
        default=[],
        metavar="FILE",
        help="summarize declared intervals for speech IDs only; not measured audio",
    )
    args = parser.parse_args()
    paths = (args.reviewed_nonspeech, args.references, args.baseline, args.candidate)
    if any(len(values) != 1 for values in paths) or len(args.reviewed_audio) > 1 or len(args.speech_windows) > 1:
        parser.error("repeated argument")

    try:
        report = compare_mixed(
            args.reviewed_nonspeech[0],
            args.references[0],
            args.baseline[0],
            args.candidate[0],
            reviewed_audio=args.reviewed_audio[0] if args.reviewed_audio else None,
            speech_windows=args.speech_windows[0] if args.speech_windows else None,
        )
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError):
        print("jev-mixed-speech: invalid input or mismatched clip inventory", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

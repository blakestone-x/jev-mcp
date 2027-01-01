"""Prepare joint Moonshine and NeMo Choices or score saved replies offline. No provider is called."""

import json
import sys
from pathlib import Path

from ._joint_choice import JointClip, plan, request_id
from ._joint_score import evaluate
from ._local_output import write_new_private
from ._rank_baseline import MAX_BYTES, MAX_LINE_BYTES
from .choice_capture import PrivateArguments, require_raw_approval


def _packets(clips: tuple[JointClip, ...]) -> bytes:
    data = bytearray()
    for clip in clips:
        row = {
            "utterance_id": clip.key,
            "request_id": request_id(clip),
            "arguments": clip.observation.choice_request(),
        }
        line = json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        if len(line) > MAX_LINE_BYTES or len(data) + len(line) + 1 > MAX_BYTES:
            raise ValueError("request export too large")
        data.extend(line)
        data.extend(b"\n")
    return bytes(data)


def main() -> int:
    parser = PrivateArguments(
        description=__doc__, allow_abbrev=False,
        epilog="Prepare with --requests and --allow-raw-text, or score with --replies and --references.",
    )
    for name, description in (
        ("moonshine", "saved Moonshine complete-beam JSONL"),
        ("nemo", "saved NeMo beam JSONL"),
        ("context", "local context JSONL for the same clips"),
    ):
        parser.add_argument(f"--{name}", type=Path, action="append", required=True, metavar="FILE", help=description)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--requests", type=Path, action="append", default=[], metavar="NEWFILE",
                      help="save private request JSONL for every clip, including shared picks")
    mode.add_argument("--replies", type=Path, action="append", default=[], metavar="FILE",
                      help="score saved reply JSONL")
    parser.add_argument("--allow-raw-text", action="count", default=0, help="approve raw text in --requests only")
    parser.add_argument("--references", type=Path, action="append", default=[], metavar="FILE",
                        help="reviewed reference JSONL for scoring only")
    args = parser.parse_args()
    paths = (args.moonshine, args.nemo, args.context, args.requests, args.replies, args.references)
    if any(len(values) > 1 for values in paths):
        parser.error("repeated argument")
    if args.allow_raw_text != len(args.requests) or len(args.references) != len(args.replies):
        parser.error("incomplete or mixed modes")

    try:
        clips = plan(args.moonshine[0], args.nemo[0], args.context[0])
        if args.requests:
            require_raw_approval(args.allow_raw_text == 1)
            write_new_private(args.requests[0], _packets(clips))
            report = {"requests": len(clips), "shared": sum(clip.shared_id is not None for clip in clips)}
        else:
            report = evaluate(clips, args.replies[0], args.references[0])
        output = json.dumps(report, indent=2, allow_nan=False)
    except (OSError, ValueError, RuntimeError):
        print("jev-joint-choice: invalid inputs or could not create a new private output", file=sys.stderr)
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

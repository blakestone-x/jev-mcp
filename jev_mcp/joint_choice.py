"""Prepare joint Moonshine and NeMo Choices or score saved replies offline. No provider is called."""

import json
import sys
from pathlib import Path
from typing import cast

from ._joint_choice import JointClip, plan, request_id
from ._joint_score import evaluate
from ._local_output import write_new_private
from ._rank_baseline import MAX_BYTES, MAX_LINE_BYTES
from .choice_capture import PrivateArguments, require_raw_approval


def encode_packets(clips: tuple[JointClip, ...]) -> bytes:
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
    style = parser.add_mutually_exclusive_group()
    style.add_argument("--matched", action="count", default=0, help="compare Gated against Always per clip in JSON")
    style.add_argument("--html", action="count", default=0, help="render the matched report as standalone HTML")
    parser.add_argument("--require-preserved", action="count", default=0,
                        help="include matched counts and exit 1 after reporting if Gated loses any Always exact match")
    args = parser.parse_args()
    paths = (args.moonshine, args.nemo, args.context, args.requests, args.replies, args.references)
    scoring = (args.matched, args.html, args.require_preserved)
    if max(scoring) > 1 or any(len(values) > 1 for values in paths):
        parser.error("repeated argument")
    if args.allow_raw_text != len(args.requests) or len(args.references) != len(args.replies):
        parser.error("incomplete or mixed modes")

    if args.requests and any(scoring):
        parser.error("scoring flags require replies")

    status = 0
    try:
        clips = plan(args.moonshine[0], args.nemo[0], args.context[0])
        if args.requests:
            require_raw_approval(args.allow_raw_text == 1)
            write_new_private(args.requests[0], encode_packets(clips))
            report: dict[str, object] = {
                "requests": len(clips), "shared": sum(clip.shared_id is not None for clip in clips),
            }
        else:
            report = evaluate(clips, args.replies[0], args.references[0], matched=any(scoring))
            if args.require_preserved and cast(dict[str, int], report["matched"])["lost_exact"] > 0:
                status = 1
        if args.html:
            from ._joint_html import render

            output = render(report)
        else:
            output = json.dumps(report, indent=2, allow_nan=False) + "\n"
        sys.stdout.buffer.write(output.encode("utf-8"))
    except (OSError, ValueError, RuntimeError):
        print("jev-joint-choice: invalid inputs or could not create a new private output", file=sys.stderr)
        return 2
    return status


if __name__ == "__main__":
    raise SystemExit(main())

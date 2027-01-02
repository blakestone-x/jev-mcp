"""Replay three fictional bookings at every saved depth. No ASR or provider runs."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

FIXTURES = Path(__file__).resolve().with_name("consensus")
ROOT = FIXTURES.parents[2]


def fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_bytes())


def build(directory: Path) -> tuple[Path, Path, Path]:
    from jev_mcp._field_support import build_request

    review = fixture("review.json")
    first, second = fixture("first-result.json"), fixture("second-result.json")
    reviews = [review]
    exports = [fixture("nemo.jsonl")]
    recordings = [
        {"utterance_id": review["utterance_id"], "arguments": fixture(f"{name}-args.json"), "result": result}
        for name, result in (("first", first), ("second", second))
    ]

    def add(key: str, transcript: str, readings: list[tuple[str, dict[str, Any]]]) -> None:
        case = {**review["case"], "transcript": transcript}
        reviews.append({"utterance_id": key, "case": case})
        beams = [[text, -rank] for rank, (text, _) in enumerate(readings, 1)]
        exports.append({"utterance_id": key, "pred_text": readings[0][0], "beams": beams})
        for text, result in readings:
            args = build_request({**case, "transcript": text})
            recordings.append({"utterance_id": key, "arguments": args, "result": result})

    # Two faithful readings, then a reversal on the lunch room.
    booking = "Book a guided tour. No audio guides. Yes to the lunch room."
    correct = fixture("second-result.json")
    correct["answers"]["lunch_room"] = first["answers"]["lunch_room"]
    add("museum-02", booking, [
        (booking, correct),
        ("Book a guided tour, no audio guides, yes to the lunch room.", correct),
        ("Book a guided tour. No audio guides. No to the lunch room.", second),
    ])
    # A single reading misses the refusal; no deeper rank can dispute it.
    add("museum-03", "Guided tour and lunch room, please. No audio guides.", [
        ("Guided tour and lunch room, please. Add audio guides.", first),
    ])

    def save(name: str, rows: list[dict[str, Any]]) -> Path:
        path = directory / name
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    return save("reviews.jsonl", reviews), save("nemo.jsonl", exports), save("recordings.jsonl", recordings)


def main() -> int:
    from jev_mcp._local_output import write_new_private
    from jev_mcp.choice_capture import PrivateArguments

    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--html", action="count", default=0, help="show a standalone page instead of JSON")
    parser.add_argument("--output", type=Path, action="append", default=[], metavar="NEW_PATH",
                        help="save the report to a new file instead of stdout")
    args = parser.parse_args()
    if args.html > 1 or len(args.output) > 1:
        parser.error("repeated argument")

    try:
        with TemporaryDirectory() as temp:
            reviews, export, recordings = build(Path(temp))
            payload = subprocess.check_output(
                [sys.executable, "-B", "-S", "-m", "jev_mcp.field_depth", reviews,
                 "--nemo", export, "--recordings", recordings], cwd=ROOT, timeout=30,
            )
        if args.html:
            from jev_mcp._field_depth_html import render

            payload = render(json.loads(payload), demo=True).encode("utf-8")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print("Could not replay the fictional bookings.", file=sys.stderr)
        return 2
    try:
        if args.output:
            write_new_private(args.output[0], payload)
        else:
            sys.stdout.buffer.write(payload)
    except ValueError as exc:
        print(f"Could not save report: {exc}", file=sys.stderr)
        return 2
    except OSError:
        print("Could not write report.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())

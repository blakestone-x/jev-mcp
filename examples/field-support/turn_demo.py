"""Replay four ways to link fictional museum replies to one follow-up question."""

import sys
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from jev_mcp._field_consensus import requests_for
from jev_mcp._field_io import read_object, read_recordings
from jev_mcp._field_turn import turn_review
from jev_mcp._local_output import write_new_private
from jev_mcp._rank_baseline import utterance_id
from jev_mcp.choice_capture import PrivateArguments
from jev_mcp.glossary_eval import read_saved

DATA = Path(__file__).resolve().with_name("consensus")


def scenarios(*, timed: bool = False) -> list[dict[str, Any]]:
    review = read_object(DATA / "review.json", "review")
    key = utterance_id(review["utterance_id"], set())
    case = review["case"]
    ranked, _ = read_saved("nemo", DATA / "nemo.jsonl")
    if len(ranked) != 1 or ranked[0][0] != key:
        raise ValueError("unexpected export")
    texts = list(dict.fromkeys(ranked[0][1]))
    pairs = [[DATA / f"{name}-args.json", DATA / f"{name}-result.json"] for name in ("first", "second")]
    captures = read_recordings(requests_for(case, texts), pairs)

    original = read_object(DATA / "turn.json", "turn")
    turns: list[dict[str, object]] = []
    # Keep the original first, then link only 5, both, or neither.
    changes: tuple[dict[int, str], ...] = ({}, {4: "audio-old", 5: "audio-now"}, {5: "audio-now"}, {4: "audio-old"})
    for links in changes:
        turn = deepcopy(original)
        for reply in cast(list[dict[str, Any]], turn["replies"]):
            if reply["offset"] in links:
                reply["prompt_id"] = links[reply["offset"]]
        turns.append(turn)
    if timed:
        turns.append(read_object(DATA / "timed-turn.json", "timed turn"))

    rows: list[dict[str, Any]] = []
    for turn in turns:
        report, reasons = turn_review(key, case, texts, captures, turn)
        rows.append({"turn": turn, "report": report, "reasons": reasons})
    return rows


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--markdown", action="count", default=0,
                        help="include a fifth, timed contrast and render Markdown instead of HTML")
    parser.add_argument("--output", type=Path, action="append", default=[], metavar="NEW_PATH",
                        help="save the replay to a new file instead of stdout")
    args = parser.parse_args()
    if len(args.output) > 1 or args.markdown > 1:
        parser.error("repeated option")
    try:
        if args.markdown:
            from _turn_markdown import render
        else:
            from _turn_html import render

        page = render(scenarios(timed=bool(args.markdown))).encode("utf-8")
    except (ImportError, OSError, ValueError, TypeError, LookupError, RuntimeError):
        print("Could not replay the fictional turn.", file=sys.stderr)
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

"""Audit field agreement by transcript depth across saved cases. No provider is called."""

import json
import sys
from pathlib import Path
from typing import cast

from ._field_depth import field_depth
from ._local_output import write_new_private
from ._nbest_io import exact_object
from ._rank_baseline import read_jsonl, utterance_id
from .choice_capture import PrivateArguments
from .glossary_eval import read_saved

Pair = tuple[dict[str, object], dict[str, object]]


def _reviews(path: Path) -> dict[str, object]:
    rows, _ = read_jsonl(path)
    seen: set[str] = set()
    cases: dict[str, object] = {}
    for _, raw in rows:
        row = exact_object(raw, {"utterance_id", "case"}, "review")
        cases[utterance_id(row["utterance_id"], seen)] = row["case"]
    return cases


def _recordings(path: Path) -> dict[str, list[Pair]]:
    rows, _ = read_jsonl(path)
    recordings: dict[str, list[Pair]] = {}
    for _, raw in rows:
        row = exact_object(raw, {"utterance_id", "arguments", "result"}, "recording")
        key = utterance_id(row["utterance_id"], set())
        arguments, result = row["arguments"], row["result"]
        if not isinstance(arguments, dict) or not isinstance(result, dict):
            raise ValueError
        recordings.setdefault(key, []).append(cast(Pair, (arguments, result)))
    return recordings


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("reviews", type=Path, metavar="REVIEWS", help="JSONL: utterance_id and reviewed case")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--nemo", type=Path, action="append", metavar="EXPORT", help="NeMo beam JSONL")
    source.add_argument("--moonshine", type=Path, action="append", metavar="EXPORT",
                        help="Moonshine complete-beam JSONL")
    parser.add_argument("--recordings", type=Path, required=True, action="append", metavar="SAVED",
                        help="JSONL: utterance_id, arguments and result (jev_ask structuredContent) per distinct text")
    parser.add_argument("--html", action="count", default=0, help="render a self-contained HTML report instead of JSON")
    parser.add_argument("--output", type=Path, action="append", default=[], metavar="NEW_PATH",
                        help="save UTF-8 output to a new local file instead of stdout")
    args = parser.parse_args()
    paths = args.nemo or args.moonshine
    if max(len(paths), len(args.recordings), args.html, len(args.output)) > 1:
        parser.error("repeated option")

    error = "invalid or unreadable reviews"
    try:
        cases = _reviews(args.reviews)
        error = "invalid or unreadable candidate export"
        ranked, _ = read_saved("nemo" if args.nemo else "moonshine", paths[0])
        error = "invalid or unreadable recordings"
        recordings = _recordings(args.recordings[0])
        error = "invalid cases or mismatched reviews, export or recordings"
        report = field_depth(cases, dict(ranked), recordings)
        error = "could not render report"
        if args.html:
            from ._field_depth_html import render

            text = render(report)
        else:
            text = json.dumps(report, allow_nan=False, indent=2) + "\n"
        payload = text.encode("utf-8")
    except (OSError, ValueError, RuntimeError):
        print(f"jev-field-depth: {error}", file=sys.stderr)
        return 2

    try:
        if args.output:
            write_new_private(args.output[0], payload)
        else:
            sys.stdout.buffer.write(payload)
    except (OSError, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else "could not write report"
        print(f"jev-field-depth: {detail}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

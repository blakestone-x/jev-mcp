"""Compare top-1 field choices with agreement across saved transcripts offline. No provider is called."""

import json
import sys
from pathlib import Path

from ._field_consensus import evaluate_consensus, requests_for
from ._field_io import read_object, read_recordings
from ._field_reask import reask, reask_bounds
from ._field_turn import turn_report
from ._nbest_io import exact_object
from ._rank_baseline import utterance_id
from ._transcribe_turn import stream_turn, timed_turn
from .choice_capture import PrivateArguments
from .glossary_eval import read_saved


def main() -> int:
    parser = PrivateArguments(
        description=__doc__, allow_abbrev=False,
        epilog="One matching utterance only. Number distinct texts h1, h2, ... in order of first appearance.",
    )
    parser.add_argument("review", type=Path, metavar="REVIEW", help="JSON object with utterance_id and reviewed case")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--nemo", type=Path, action="append", default=[], metavar="FILE", help="NeMo beam JSONL")
    source.add_argument("--moonshine", type=Path, action="append", default=[], metavar="FILE",
                        help="Moonshine complete-beam JSONL")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--request", action="append", default=[], metavar="SLOT",
                      help="print one private jev_ask request (e.g. h1); requires --allow-raw-text")
    mode.add_argument("--recorded", type=Path, action="append", default=[], nargs=2, metavar=("ARGS", "RESULT"),
                      help="supply one pair per distinct text in any order, with separate result files")
    replay = parser.add_mutually_exclusive_group()
    replay.add_argument("--plan", action="count", default=0,
                        help="with --recorded, list disputed field IDs for follow-up")
    replay.add_argument("--followup", type=Path, action="append", default=[], metavar="FILE",
                        help="with --recorded, score explicit follow-up reviews and print counts only")
    replay.add_argument("--partial", type=Path, action="append", default=[], metavar="FILE",
                        help="with --recorded, bound follow-up counts; include every field, using null for unobserved")
    replay.add_argument("--turn", type=Path, action="append", default=[], metavar="FILE",
                        help="with --recorded, check a disputed field after transfer using delivery order (v1) "
                             "or delivery order and speech timing (v2); print status and counts only")
    timing = parser.add_mutually_exclusive_group()
    timing.add_argument("--transcribe", type=Path, action="append", default=[], nargs=2, metavar=("LINKS", "RESULTS"),
                        help="with --turn v1 and --recorded, apply linked times from saved Amazon Transcribe results")
    timing.add_argument("--transcribe-stream", type=Path, action="append", default=[], nargs=2,
                        metavar=("LINKS", "EVENTS"), help="with --turn v1 and --recorded, use saved Transcribe "
                        "events in JSONL order; count partials but link only caller finals")
    parser.add_argument("--allow-raw-text", action="count", default=0, help="approve raw text on stdout for --request")
    args = parser.parse_args()
    paths = args.nemo or args.moonshine
    if len(paths) != 1 or len(args.request) > 1 or args.allow_raw_text != len(args.request):
        parser.error("invalid source, request or raw text approval")
    modifiers = args.plan + len(args.followup) + len(args.partial) + len(args.turn)
    if modifiers > 1 or (modifiers and not args.recorded):
        parser.error("expected one follow-up option with recordings only")
    timing_files = args.transcribe or args.transcribe_stream
    if len(timing_files) > 1 or (timing_files and not args.turn):
        parser.error("expected one Transcribe pair with a turn only")

    error = "invalid or unreadable review"
    try:
        review = exact_object(read_object(args.review, "review"), {"utterance_id", "case"}, "review")
        key = utterance_id(review["utterance_id"], set())
        case = review["case"]
        error = "expected one matching export row with at least two distinct texts"
        ranked, _ = read_saved("nemo" if args.nemo else "moonshine", paths[0])
        if len(ranked) != 1 or ranked[0][0] != key:
            raise ValueError
        texts = list(dict.fromkeys(ranked[0][1]))
        if len(texts) < 2:
            raise ValueError
        error = "invalid case or candidate texts"
        requests = requests_for(case, texts)
        if args.request:
            error = "unknown request slot"
            slot = args.request[0]
            if slot not in requests:
                raise ValueError
            result = requests[slot]
        else:
            error = "expected one matching recording per distinct text"
            if len(args.recorded) != len(requests):
                raise ValueError
            captures = read_recordings(requests, args.recorded)
            if args.plan:
                error = "invalid follow-up plan inputs"
                result = reask(key, case, texts, captures)
            elif args.followup:
                error = "invalid, mismatched or unreadable follow-up"
                result = reask(key, case, texts, captures, read_object(args.followup[0], "followup"))
            elif args.partial:
                error = "invalid, mismatched or unreadable partial follow-up"
                result = reask_bounds(key, case, texts, captures, read_object(args.partial[0], "partial"))
            elif args.turn:
                error = "invalid, mismatched or unreadable follow-up turn"
                turn = read_object(args.turn[0], "turn")
                counts = None
                if timing_files:
                    error = "expected a v1 turn with matching Transcribe links and results"
                    path, results = timing_files[0]
                    links = read_object(path, "links")
                    if args.transcribe_stream:
                        turn, counts = stream_turn(turn, links, results)
                    else:
                        turn = timed_turn(turn, links, results)
                result = turn_report(key, case, texts, captures, turn)
                if counts is not None:
                    result = {"schema": "jev-transcribe-stream-report/v1", "counts": counts, "turn": result}
            else:
                result = evaluate_consensus(case, texts, captures)
        error = "could not write JSON output"
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        sys.stdout.buffer.write(payload.encode("utf-8"))
    except (OSError, ValueError, RuntimeError):
        print(f"jev-field-consensus: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

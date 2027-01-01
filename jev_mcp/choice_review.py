"""Prepare a transcript-bearing review packet or score a recorded Choice against two reviews."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Literal, get_args

from . import _review_junit
from ._choice_review import MAX_REVIEW_BYTES, make_packet, reconcile
from .choice_capture import PrivateArguments, require_raw_approval
from .choice_compare import read_replay_evidence
from .glossary_eval import read_reviewed_references, read_saved
from .nbest import Decision

Outcome = Literal[
    "accepted_pick", "wrong_pick", "required_hold", "unsafe_pick", "missed_pick", "unavailable", "unresolved"
]


def _outcome(acceptable: tuple[str, ...] | None, pick: str | None, *, unavailable: bool = False) -> Outcome:
    if acceptable is None:
        return "unresolved"
    if unavailable:
        return "unavailable"
    if not acceptable:
        return "required_hold" if pick is None else "unsafe_pick"
    if pick is None:
        return "missed_pick"
    return "accepted_pick" if pick in acceptable else "wrong_pick"


def choice_outcome(acceptable: tuple[str, ...] | None, candidates: list[str], decision: Decision) -> Outcome:
    # Replay validation binds canonical h1..h8 IDs to this exact candidate order.
    selected = decision["selected_id"]
    pick = candidates[int(selected[1:]) - 1] if selected is not None else None
    return _outcome(acceptable, pick, unavailable=decision["reason"] == "invalid_choice")


def _report(
    ranked: list[tuple[str, list[str]]],
    reviews: dict[str, tuple[str, ...] | None],
    decisions: dict[str, Decision],
    *,
    markdown: bool = False,
) -> dict[str, object] | str:
    pairs: Counter[tuple[str, str]] = Counter()
    rank1: dict[str, int] = dict.fromkeys(get_args(Outcome), 0)
    choice = rank1.copy()
    holds: dict[str, int] = dict.fromkeys(("context_abstains", "acoustic_guard", "context_weak", "invalid_choice"), 0)
    for key, candidates in ranked:
        acceptable = reviews[key]
        before = _outcome(acceptable, candidates[0])
        decision = decisions[key]
        if decision["selected_id"] is None:
            holds[decision["reason"]] += 1
        after = choice_outcome(acceptable, candidates, decision)
        rank1[before] += 1
        choice[after] += 1
        pairs[before, after] += 1

    if markdown:
        from ._review_markdown import render

        return render(pairs, holds)
    return {
        "schema": "jev-choice-review-report/v1",
        "utterances": len(ranked),
        "rank1": rank1,
        "choice": choice,
        "choice_hold_reasons": holds,
    }


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--nemo", type=Path, action="append", metavar="FILE", help="saved NeMo beam JSONL")
    source.add_argument("--moonshine", type=Path, action="append", metavar="FILE",
                        help="saved complete-beam Moonshine JSONL")
    parser.add_argument("--references", required=True, type=Path, help="reviewed reference JSONL")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--allow-raw-text", action="store_true", help="print a blank packet containing raw text")
    modes.add_argument("--inventory", action="store_true", help="print Test Receipt inventory without replays")
    modes.add_argument("--junit", action="store_true", help="print Choice JUnit XML; exit 1 unless all tests pass")
    modes.add_argument("--markdown", action="store_true", help="show paired outcomes in Markdown instead of JSON")
    scoring = parser.add_argument_group("review inputs (both packets required except for blank export)")
    scoring.add_argument("--left", type=Path, help="first completed review packet")
    scoring.add_argument("--right", type=Path, help="second completed review packet")
    scoring.add_argument("--replays", type=Path, help="recorded Choice JSONL, required only for scoring")
    args = parser.parse_args()
    exports = args.nemo or args.moonshine
    if len(exports) != 1:
        parser.error("expected one candidate export")
    inputs = (args.left, args.right, args.replays)
    if args.inventory:
        if not args.left or not args.right or args.replays is not None:
            parser.error("inventory requires both reviews without replays")
    elif any(inputs) or args.markdown or args.junit:
        if not all(inputs) or args.allow_raw_text:
            parser.error("scoring requires both reviews and replays without --allow-raw-text")
    else:
        try:
            require_raw_approval(args.allow_raw_text)
        except ValueError as exc:
            print(f"jev-choice-review: {exc}", file=sys.stderr)
            return 2

    status = 0
    stage = "candidate export"
    try:
        ranked, _ = read_saved("nemo" if args.nemo else "moonshine", exports[0])
        stage = "references"
        refs, _ = read_reviewed_references(args.references)
        stage = "review cohort"
        packet = make_packet(ranked, refs)
        result: dict[str, object] | str
        if args.allow_raw_text:
            result = packet
        else:
            stage = "review packets"
            reviews = reconcile(packet, args.left, args.right)
            basis = packet["basis"]
            if not isinstance(basis, str):
                raise ValueError("invalid packet basis")
            if args.replays is None:
                result = _review_junit.inventory(basis, reviews)
            else:
                stage = "Choice replays"
                decisions = read_replay_evidence(args.replays, ranked).decisions
                if args.junit:
                    outcomes: dict[str, str] = {
                        key: choice_outcome(reviews[key], candidates, decisions[key]) for key, candidates in ranked
                    }
                    result, status = _review_junit.render(basis, reviews, outcomes)
                else:
                    result = _report(ranked, reviews, decisions, markdown=args.markdown)
    except (OSError, ValueError, RecursionError):
        print(f"jev-choice-review: invalid or unreadable {stage}", file=sys.stderr)
        return 2
    text = result if isinstance(result, str) else json.dumps(result, indent=2, allow_nan=False) + "\n"
    output = text.encode("utf-8")
    if len(output) > MAX_REVIEW_BYTES:
        print("jev-choice-review: output exceeds the 4 MiB review limit", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(output)
    return status


if __name__ == "__main__":
    raise SystemExit(main())

"""Prepare a transcript-bearing review packet or score a recorded Choice against two reviews."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Literal, get_args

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
        selected, reason = decision["selected_id"], decision["reason"]
        # Replay validation binds canonical h1..h8 IDs to this exact candidate order.
        pick = candidates[int(selected[1:]) - 1] if selected is not None else None
        if pick is None:
            holds[reason] += 1
        after = _outcome(acceptable, pick, unavailable=reason == "invalid_choice")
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
    parser.add_argument("--nemo", required=True, type=Path, help="saved NeMo beam JSONL")
    parser.add_argument("--references", required=True, type=Path, help="reviewed reference JSONL")
    parser.add_argument("--allow-raw-text", action="store_true", help="print a blank packet containing raw text")
    scoring = parser.add_argument_group("counts-only scoring (requires all three files instead of --allow-raw-text)")
    scoring.add_argument("--left", type=Path, help="first completed review packet")
    scoring.add_argument("--right", type=Path, help="second completed review packet")
    scoring.add_argument("--replays", type=Path, help="recorded Choice JSONL")
    scoring.add_argument("--markdown", action="store_true", help="show paired outcomes in Markdown instead of JSON")
    args = parser.parse_args()
    inputs = (args.left, args.right, args.replays)
    if any(inputs) or args.markdown:
        if not all(inputs) or args.allow_raw_text:
            parser.error("scoring requires both reviews and replays without --allow-raw-text")
    else:
        try:
            require_raw_approval(args.allow_raw_text)
        except ValueError as exc:
            print(f"jev-choice-review: {exc}", file=sys.stderr)
            return 2

    stage = "candidate export"
    try:
        ranked, _ = read_saved("nemo", args.nemo)
        stage = "references"
        refs, _ = read_reviewed_references(args.references)
        stage = "review cohort"
        result: dict[str, object] | str = make_packet(ranked, refs)
        if args.replays is not None:
            stage = "review packets"
            reviews = reconcile(result, args.left, args.right)
            stage = "Choice replays"
            replay = read_replay_evidence(args.replays, ranked)
            result = _report(ranked, reviews, replay.decisions, markdown=args.markdown)
    except (OSError, ValueError, RecursionError):
        print(f"jev-choice-review: invalid or unreadable {stage}", file=sys.stderr)
        return 2
    text = result if isinstance(result, str) else json.dumps(result, indent=2, allow_nan=False) + "\n"
    output = text.encode("utf-8")
    if len(output) > MAX_REVIEW_BYTES:
        print("jev-choice-review: output exceeds the 4 MiB review limit", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

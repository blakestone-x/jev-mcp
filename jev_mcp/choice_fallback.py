"""Simulate two fallback policies on a frozen recorded-Choice comparison; never act."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Literal, TypedDict

from .choice_compare import Comparison, compare
from .glossary_eval import Adapter
from .nbest_eval import Wer, wer

SCHEMA = "jev-choice-fallback/v1"
Source = Literal["recorded_choice", "first_pick", "glossary"]


class PolicyCase(TypedDict):
    source: Source
    selected_rank: int
    edits: int


class Case(TypedDict):
    utterance_id: str
    first_pick: PolicyCase
    glossary: PolicyCase


class WholeCohort(TypedDict):
    wer: Wer
    fallback_utterances: int
    fallback_reference_words: int
    fallback_edits: int


class Fallbacks(TypedDict):
    first_pick: WholeCohort
    glossary: WholeCohort


class Paired(TypedDict):
    first_pick_fewer: int
    glossary_fewer: int
    tied: int


class Report(TypedDict):
    schema: str
    comparison: Comparison
    fallbacks: Fallbacks
    paired: Paired
    outcomes: list[Case]


def simulate(comparison: Comparison) -> Report:
    """Use the validated comparison's recorded counts, not candidate text."""
    outcomes: list[Case] = []
    paired: Paired = {"first_pick_fewer": 0, "glossary_fewer": 0, "tied": 0}
    words = fallback_words = abstained = 0
    first_total = glossary_total = first_fallback_total = glossary_fallback_total = 0
    for row in comparison["outcomes"]:
        choice, glossary = row["choice"], row["glossary"]
        rank, edits = choice["selected_rank"], choice["choice_edits"]
        first_policy: PolicyCase
        glossary_policy: PolicyCase
        if rank is None and edits is None:
            # Preserve the recorded abstention in comparison; only these
            # hypothetical branches borrow a rank and errors from a baseline.
            first_policy = {"source": "first_pick", "selected_rank": 1, "edits": row["acoustic_top1_edits"]}
            glossary_policy = {"source": "glossary", "selected_rank": glossary["selected_rank"],
                               "edits": glossary["glossary_edits"]}
            abstained += 1
            fallback_words += row["reference_words"]
            first_fallback_total += first_policy["edits"]
            glossary_fallback_total += glossary_policy["edits"]
        elif rank is not None and edits is not None:
            first_policy = {"source": "recorded_choice", "selected_rank": rank, "edits": edits}
            glossary_policy = {"source": "recorded_choice", "selected_rank": rank, "edits": edits}
        else:
            raise ValueError("recorded Choice rank and edits disagree on whether it abstained")

        words += row["reference_words"]
        first_total += first_policy["edits"]
        glossary_total += glossary_policy["edits"]
        if first_policy["edits"] < glossary_policy["edits"]:
            paired["first_pick_fewer"] += 1
        elif glossary_policy["edits"] < first_policy["edits"]:
            paired["glossary_fewer"] += 1
        else:
            paired["tied"] += 1
        outcomes.append({
            "utterance_id": row["utterance_id"], "first_pick": first_policy, "glossary": glossary_policy,
        })
    return {
        "schema": SCHEMA, "comparison": comparison,
        "fallbacks": {
            "first_pick": {
                "wer": wer(first_total, words), "fallback_utterances": abstained,
                "fallback_reference_words": fallback_words, "fallback_edits": first_fallback_total,
            },
            "glossary": {
                "wer": wer(glossary_total, words), "fallback_utterances": abstained,
                "fallback_reference_words": fallback_words, "fallback_edits": glossary_fallback_total,
            },
        },
        "paired": paired, "outcomes": outcomes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    arms = parser.add_mutually_exclusive_group(required=True)
    arms.add_argument("--nemo", type=Path, help="saved NeMo beam JSONL")
    arms.add_argument("--moonshine", type=Path, help="saved complete-beam Moonshine JSONL")
    parser.add_argument("--references", required=True, type=Path, help="separate exact-cohort reference JSONL")
    parser.add_argument("--glossary", required=True, type=Path, help="separate reviewed phrase glossary JSON")
    parser.add_argument("--choice-replays", required=True, type=Path, help="local observations and cached Choice JSONL")
    args = parser.parse_args()
    adapter: Adapter = "nemo" if args.nemo is not None else "moonshine"
    export = args.nemo if args.nemo is not None else args.moonshine
    try:
        report = simulate(compare(adapter, export, args.references, args.glossary, args.choice_replays))
    except ValueError as exc:
        print(f"jev-choice-fallback: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

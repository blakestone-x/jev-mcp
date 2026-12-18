"""Compare two declared glossary vocabularies on one frozen saved decoder export."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Literal, TypedDict

from ._rank_baseline import score
from .glossary_eval import (
    Adapter,
    Lexicon,
    Outcome,
    Promotions,
    Reason,
    Source,
    read_glossary,
    read_reviewed_references,
    read_saved,
    score_policy,
)
from .nbest_eval import Wer

SCHEMA = "jev-glossary-compare/v1"
Effect = Literal["kept", "improved", "worsened", "tied"]


class Glossaries(TypedDict):
    phrase_count: int
    matched_sha256: str
    mismatched_sha256: str


class Arm(TypedDict):
    wer: Wer
    promotions: Promotions


class PairCounts(TypedDict):
    matched_fewer: int
    mismatched_fewer: int
    tied: int


class CaseArm(TypedDict):
    selected_rank: int
    reason: Reason
    glossary_edits: int
    effect: Effect


class Case(TypedDict):
    utterance_id: str
    reference_words: int
    candidate_count: int
    acoustic_top1_edits: int
    closed_set_oracle_edits: int
    matched: CaseArm
    mismatched: CaseArm


class Comparison(TypedDict):
    schema: str
    source: Source
    references_sha256: str
    utterances: int
    glossaries: Glossaries
    acoustic_top1: Wer
    closed_set_oracle: Wer
    matched: Arm
    mismatched: Arm
    between_arms: PairCounts
    outcomes: list[Case]


def _glossary(path: Path, label: str) -> tuple[Lexicon, str]:
    try:
        return read_glossary(path)
    except (OSError, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable input"
        raise ValueError(f"{label} glossary: {detail}") from exc


def _case_arm(row: Outcome) -> CaseArm:
    effect: Effect
    rank, edits, acoustic = row["selected_rank"], row["glossary_edits"], row["acoustic_top1_edits"]
    if rank == 1:
        effect = "kept"
    elif edits < acoustic:
        effect = "improved"
    elif edits > acoustic:
        effect = "worsened"
    else:
        effect = "tied"
    return {"selected_rank": rank, "reason": row["reason"], "glossary_edits": edits, "effect": effect}


def compare(adapter: Adapter, export: Path, references: Path, matched: Path, mismatched: Path) -> Comparison:
    ranked, source = read_saved(adapter, export)
    refs, ref_digest = read_reviewed_references(references)
    matched_terms, matched_digest = _glossary(matched, "Matched")
    mismatched_terms, mismatched_digest = _glossary(mismatched, "Mismatched")
    approved = {phrase for tokens in matched_terms.values() for phrase in tokens}
    counterfactual = {phrase for tokens in mismatched_terms.values() for phrase in tokens}
    if len(approved) != len(counterfactual):
        raise ValueError("glossaries must have the same number of normalized phrases")
    if not approved.isdisjoint(counterfactual):
        raise ValueError("glossaries must be disjoint after normalization")
    top, oracle, baseline = score(ranked, refs)
    matched_wer, matched_moves, matched_rows = score_policy(ranked, refs, matched_terms, baseline)
    mismatched_wer, mismatched_moves, mismatched_rows = score_policy(ranked, refs, mismatched_terms, baseline)
    paired: PairCounts = {"matched_fewer": 0, "mismatched_fewer": 0, "tied": 0}
    cases: list[Case] = []
    for left, right in zip(matched_rows, mismatched_rows, strict=True):
        if left["glossary_edits"] < right["glossary_edits"]:
            paired["matched_fewer"] += 1
        elif right["glossary_edits"] < left["glossary_edits"]:
            paired["mismatched_fewer"] += 1
        else:
            paired["tied"] += 1
        cases.append({
            "utterance_id": left["utterance_id"], "reference_words": left["reference_words"],
            "candidate_count": left["candidate_count"], "acoustic_top1_edits": left["acoustic_top1_edits"],
            "closed_set_oracle_edits": left["closed_set_oracle_edits"],
            "matched": _case_arm(left), "mismatched": _case_arm(right),
        })
    return {
        "schema": SCHEMA, "source": source, "references_sha256": ref_digest, "utterances": len(ranked),
        "glossaries": {"phrase_count": len(approved), "matched_sha256": matched_digest,
                       "mismatched_sha256": mismatched_digest},
        "acoustic_top1": top, "closed_set_oracle": oracle,
        "matched": {"wer": matched_wer, "promotions": matched_moves},
        "mismatched": {"wer": mismatched_wer, "promotions": mismatched_moves},
        "between_arms": paired, "outcomes": cases,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    arms = parser.add_mutually_exclusive_group(required=True)
    arms.add_argument("--nemo", type=Path, help="one saved NeMo JSONL export")
    arms.add_argument("--moonshine", type=Path, help="one saved Moonshine JSONL export with declared EOS")
    parser.add_argument("--references", required=True, type=Path, help="one separate exact-cohort reference file")
    parser.add_argument("--matched-glossary", required=True, type=Path, help="declared matched glossary JSON")
    parser.add_argument("--mismatched-glossary", required=True, type=Path, help="declared mismatched glossary JSON")
    args = parser.parse_args()
    adapter: Adapter = "nemo" if args.nemo is not None else "moonshine"
    export = args.nemo if args.nemo is not None else args.moonshine
    try:
        report = compare(adapter, export, args.references, args.matched_glossary, args.mismatched_glossary)
    except ValueError as exc:
        print(f"jev-glossary-compare: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

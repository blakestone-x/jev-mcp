"""Compare recorded Jev Choices, glossary and rank 1 on one saved cohort."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import TypedDict, cast

from ._nbest_io import exact_object
from ._rank_baseline import read_jsonl, score, utterance_id
from .glossary_eval import (
    Adapter,
    Promotions,
    Source,
    read_glossary,
    read_reviewed_references,
    read_saved,
    score_policy,
)
from .glossary_eval import Reason as GlossaryReason
from .nbest import ABSTAIN, QUESTION_ID, Decision, Observation, Reason
from .nbest_eval import Wer, distance, wer, words

SCHEMA = "jev-choice-compare/v1"
CHOICE_REASONS: tuple[Reason, ...] = (
    "acoustic_guard", "context_abstains", "context_agrees", "context_override", "context_weak", "invalid_choice",
)


class GlossaryCase(TypedDict):
    selected_rank: int
    reason: GlossaryReason
    glossary_edits: int


class ChoiceCase(TypedDict):
    selected_rank: int | None
    reason: Reason
    choice_edits: int | None


class Case(TypedDict):
    utterance_id: str
    reference_words: int
    candidate_count: int
    acoustic_top1_edits: int
    closed_set_oracle_edits: int
    glossary: GlossaryCase
    choice: ChoiceCase


class Glossary(TypedDict):
    wer: Wer
    promotions: Promotions


class Choice(TypedDict):
    selected_utterances: int
    abstained_utterances: int
    selected_only: Wer
    acoustic_on_selected: Wer
    glossary_on_selected: Wer
    reason_counts: dict[str, int]


class Pairs(TypedDict):
    choice_fewer: int
    glossary_fewer: int
    tied: int


class Comparison(TypedDict):
    schema: str
    source: Source
    references_sha256: str
    glossary_sha256: str
    choice_replay_sha256: str
    utterances: int
    acoustic_top1: Wer
    closed_set_oracle: Wer
    glossary: Glossary
    choice: Choice
    paired_on_selected: Pairs
    outcomes: list[Case]


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return cast(dict[str, object], value)


def _live_order(observation: object, saved: list[str] | None) -> Observation:
    parsed = Observation.parse(observation)
    # Observation.parse sorts candidate IDs; independently validate the literal
    # saved rank order so that an out-of-order replay cannot pass by sorting.
    raw = cast(list[object], _mapping(observation)["candidates"])
    count = len(parsed.candidates) if saved is None else len(saved)
    expected = [f"h{i}" for i in range(1, count + 1)]
    if ([_mapping(row)["id"] for row in raw] != expected
            or (saved is not None and [c.text for c in parsed.candidates] != saved)):
        raise ValueError("replay candidates must exactly match saved IDs, text and rank order")
    scores = [row.acoustic_score for row in parsed.candidates]
    if any(left < right for left, right in zip(scores[:-1], scores[1:], strict=True)):
        raise ValueError("caller-supplied acoustic scores must preserve saved rank order")
    return parsed


def _unit(value: object) -> bool:
    return type(value) in (int, float) and 0 <= cast(int | float, value) <= 1


def _decision(observation: Observation, response: object) -> Decision:
    envelope = _mapping(response)
    ok = envelope.get("ok")
    if ok is not True and ok is not False:
        raise ValueError("recorded Choice needs a Boolean ok field")
    if ok is False and "answers" in envelope:
        raise ValueError("recorded failed Choice cannot also carry answers")
    decision = observation.decide(envelope)
    if ok is True:
        if decision["reason"] == "invalid_choice":
            raise ValueError("recorded successful Choice is inconsistent with this observation")
        if decision["reason"] == "context_abstains":
            # The adapter permits a minimal abstain answer. If the capture
            # includes probabilities or confidence, still reject invalid data.
            answer = _mapping(_mapping(envelope["answers"])[QUESTION_ID])
            if "confidence" in answer and not _unit(answer["confidence"]):
                raise ValueError("recorded abstention contains invalid confidence")
            if "probabilities" in answer:
                support = _mapping(answer["probabilities"])
                allowed = {ABSTAIN, *(row.id for row in observation.candidates)}
                if not support.keys() <= allowed or not all(_unit(value) for value in support.values()):
                    raise ValueError("recorded abstention contains invalid or foreign probabilities")
    return decision


def validate_replay(observation: object, response: object, saved: list[str] | None = None) -> Decision:
    """Apply archived replay checks, joining exact decoder text when a saved list is supplied."""
    return _decision(_live_order(observation, saved), response)


def read_replays(path: Path, ranked: list[tuple[str, list[str]]]) -> tuple[dict[str, Decision], str]:
    saved = dict(ranked)
    if any(not 2 <= len(candidates) <= 8 for candidates in saved.values()):
        raise ValueError("Choice comparison requires 2 to 8 saved candidates in every case; no truncation")
    try:
        records, digest = read_jsonl(path)
    except (OSError, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable input"
        raise ValueError(f"Choice replays: {detail}") from exc
    seen: set[str] = set()
    by_case: dict[str, tuple[int, dict[str, object]]] = {}
    for number, row in records:
        try:
            record = exact_object(row, {"utterance_id", "observation", "choice_response"}, "Choice replay row")
            ident = utterance_id(record["utterance_id"], seen)
        except ValueError as exc:
            raise ValueError(f"Choice replay line {number}: {exc}") from exc
        by_case[ident] = (number, record)
    missing, extra = saved.keys() - seen, seen - saved.keys()
    if missing or extra:
        raise ValueError(f"Choice replay IDs differ from saved cohort: {len(missing)} missing, {len(extra)} extra")
    decisions: dict[str, Decision] = {}
    for key, candidates in ranked:
        number, record = by_case[key]
        try:
            decisions[key] = validate_replay(record["observation"], record["choice_response"], candidates)
        except ValueError as exc:
            raise ValueError(f"Choice replay line {number}: {exc}") from exc
    return decisions, digest


def compare(adapter: Adapter, export: Path, references: Path, glossary: Path, replays: Path) -> Comparison:
    ranked, source = read_saved(adapter, export)
    refs, ref_digest = read_reviewed_references(references)
    try:
        terms, glossary_digest = read_glossary(glossary)
    except (OSError, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable input"
        raise ValueError(f"Glossary: {detail}") from exc
    decisions, replay_digest = read_replays(replays, ranked)
    top, oracle, baseline = score(ranked, refs)
    glossary_wer, promotions, glossary_rows = score_policy(ranked, refs, terms, baseline)
    selected = selected_words = choice_edits = acoustic_edits = glossary_edits = 0
    reasons: Counter[str] = Counter()
    pairs: Pairs = {"choice_fewer": 0, "glossary_fewer": 0, "tied": 0}
    rows: list[Case] = []
    for (key, options), prev, gloss in zip(ranked, baseline, glossary_rows, strict=True):
        decision = decisions[key]
        reason, label = decision["reason"], decision["selected_id"]
        reasons[reason] += 1
        rank = int(label[1:]) if label is not None else None  # frozen canonical h1..h8
        edits = distance(refs[key], words(options[rank - 1])) if rank is not None else None
        if edits is not None:
            selected += 1
            selected_words += prev["reference_words"]
            choice_edits += edits
            acoustic_edits += prev["acoustic_top1_edits"]
            glossary_edits += gloss["glossary_edits"]
            if edits < gloss["glossary_edits"]:
                pairs["choice_fewer"] += 1
            elif edits > gloss["glossary_edits"]:
                pairs["glossary_fewer"] += 1
            else:
                pairs["tied"] += 1
        rows.append({
            "utterance_id": key, "reference_words": prev["reference_words"], "candidate_count": len(options),
            "acoustic_top1_edits": prev["acoustic_top1_edits"],
            "closed_set_oracle_edits": prev["closed_set_oracle_edits"],
            "glossary": {"selected_rank": gloss["selected_rank"], "reason": gloss["reason"],
                         "glossary_edits": gloss["glossary_edits"]},
            "choice": {"selected_rank": rank, "reason": reason, "choice_edits": edits},
        })
    return {
        "schema": SCHEMA, "source": source, "references_sha256": ref_digest, "glossary_sha256": glossary_digest,
        "choice_replay_sha256": replay_digest, "utterances": len(ranked),
        "acoustic_top1": top, "closed_set_oracle": oracle,
        "glossary": {"wer": glossary_wer, "promotions": promotions},
        "choice": {
            "selected_utterances": selected, "abstained_utterances": len(ranked) - selected,
            "selected_only": wer(choice_edits, selected_words),
            "acoustic_on_selected": wer(acoustic_edits, selected_words),
            "glossary_on_selected": wer(glossary_edits, selected_words),
            "reason_counts": {reason: reasons[reason] for reason in CHOICE_REASONS},
        },
        "paired_on_selected": pairs, "outcomes": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    arms = parser.add_mutually_exclusive_group(required=True)
    arms.add_argument("--nemo", type=Path, help="saved NeMo beam JSONL")
    arms.add_argument("--moonshine", type=Path, help="saved complete-beam Moonshine JSONL")
    parser.add_argument("--references", required=True, type=Path, help="one separate exact-cohort reference JSONL")
    parser.add_argument("--glossary", required=True, type=Path, help="separate reviewed phrase glossary JSON")
    parser.add_argument("--choice-replays", required=True, type=Path,
                        help="local observations and recorded Choice JSONL")
    args = parser.parse_args()
    adapter: Adapter = "nemo" if args.nemo is not None else "moonshine"
    export = args.nemo if args.nemo is not None else args.moonshine
    try:
        report = compare(adapter, export, args.references, args.glossary, args.choice_replays)
    except ValueError as exc:
        print(f"jev-choice-compare: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

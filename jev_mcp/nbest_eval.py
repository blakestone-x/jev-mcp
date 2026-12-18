"""Compare N-best replays on a small, reviewed reference corpus without provider calls."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict, cast

from ._nbest_io import exact_object, reject_duplicate_fields
from .nbest import Observation, Reason

SCHEMA = "jev-nbest-eval/v1"
MAX_CORPUS_BYTES = 262_144
MAX_CASES = 128


@dataclass(frozen=True)
class Case:
    id: str
    reference: tuple[str, ...]
    observation: Observation
    choice_response: object


class Wer(TypedDict):
    edits: int
    reference_words: int
    wer: float | None


class Outcome(TypedDict):
    case_id: str
    reference_words: int
    acoustic_top1_edits: int
    closed_set_oracle_edits: int
    selected_edits: int | None
    reason: Reason


class Evaluation(TypedDict):
    schema: str
    utterances: int
    selected_utterances: int
    abstained_utterances: int
    improved_utterances: int
    worsened_utterances: int
    unchanged_utterances: int
    reason_counts: dict[str, int]
    acoustic_top1: Wer
    closed_set_oracle: Wer
    selected_only: Wer
    acoustic_on_selected: Wer
    simulated_acoustic_fallback: Wer
    outcomes: list[Outcome]


def words(value: str) -> tuple[str, ...]:
    """Compare case-folded whitespace tokens; punctuation is not removed."""
    return tuple(value.casefold().split())


def distance(reference: tuple[str, ...], hypothesis: tuple[str, ...]) -> int:
    """Count substitutions, deletions and insertions at one edit per word."""
    previous = list(range(len(hypothesis) + 1))
    for i, expected in enumerate(reference, 1):
        current = [i]
        for k, actual in enumerate(hypothesis, 1):
            current.append(min(previous[k] + 1, current[-1] + 1, previous[k - 1] + (expected != actual)))
        previous = current
    return previous[-1]


def parse_corpus(value: object) -> list[Case]:
    data = exact_object(value, {"schema", "cases"}, "evaluation corpus")
    if data["schema"] != SCHEMA or not isinstance(data["cases"], list):
        raise ValueError("expected a jev-nbest-eval/v1 corpus with a cases array")
    rows = cast(list[object], data["cases"])
    if not 1 <= len(rows) <= MAX_CASES:
        raise ValueError(f"corpus must contain 1 to {MAX_CASES} cases")
    cases: list[Case] = []
    ids: set[str] = set()
    for row in rows:
        record = exact_object(row, {"id", "reference", "observation", "choice_response"}, "evaluation case")
        ident, reference = record["id"], record["reference"]
        if not isinstance(ident, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", ident) or ident in ids:
            raise ValueError("case IDs must be distinct lowercase ASCII identifiers")
        if not isinstance(reference, str) or not (0 < len(reference) <= 500 and reference.isprintable()):
            raise ValueError("reference must be printable and at most 500 characters")
        tokens = words(reference)
        if not tokens:
            raise ValueError("reference must have at least one word")
        ids.add(ident)
        cases.append(Case(ident, tokens, Observation.parse(record["observation"]), record["choice_response"]))
    return cases


def _wer(edits: int, count: int) -> Wer:
    return {"edits": edits, "reference_words": count, "wer": edits / count if count else None}


def evaluate(cases: list[Case]) -> Evaluation:
    outcomes: list[Outcome] = []
    reasons: Counter[str] = Counter()
    all_words = top_edits = oracle_edits = accepted_words = selected_edits = accepted_top_edits = 0
    accepted = improved = worsened = unchanged = 0
    for case in cases:
        receipt = case.observation.decide(case.choice_response)
        edits = {row.id: distance(case.reference, words(row.text)) for row in case.observation.candidates}
        top, oracle = edits[receipt["acoustic_top_id"]], min(edits.values())
        count = len(case.reference)
        all_words += count
        top_edits += top
        oracle_edits += oracle
        reasons[receipt["reason"]] += 1
        selected = edits[receipt["selected_id"]] if receipt["selected_id"] is not None else None
        if selected is not None:
            accepted += 1
            accepted_words += count
            selected_edits += selected
            accepted_top_edits += top
            improved += selected < top
            worsened += selected > top
            unchanged += selected == top
        outcomes.append({
            "case_id": case.id, "reference_words": count, "acoustic_top1_edits": top,
            "closed_set_oracle_edits": oracle, "selected_edits": selected, "reason": receipt["reason"],
        })
    return {
        "schema": SCHEMA, "utterances": len(cases), "selected_utterances": accepted,
        "abstained_utterances": len(cases) - accepted, "improved_utterances": improved,
        "worsened_utterances": worsened, "unchanged_utterances": unchanged,
        "reason_counts": dict(sorted(reasons.items())),
        "acoustic_top1": _wer(top_edits, all_words),
        "closed_set_oracle": _wer(oracle_edits, all_words),
        "selected_only": _wer(selected_edits, accepted_words),
        "acoustic_on_selected": _wer(accepted_top_edits, accepted_words),
        "simulated_acoustic_fallback": _wer(top_edits - accepted_top_edits + selected_edits, all_words),
        "outcomes": outcomes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("corpus", type=Path, help="local JSON corpus with references and captured Choice envelopes")
    args = parser.parse_args()
    try:
        if not args.corpus.is_file():
            raise ValueError("corpus must be a regular file")
        with args.corpus.open("rb") as stream:
            raw = stream.read(MAX_CORPUS_BYTES + 1)
        if len(raw) > MAX_CORPUS_BYTES:
            raise ValueError("corpus exceeds 256 KiB")
        document: object = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_fields)
        result = evaluate(parse_corpus(document))
    except (ValueError, OSError, RecursionError) as exc:
        # OSError can include the local filename; JSON decoder errors needn't
        # be shown when the corpus can contain words someone recorded.
        detail = str(exc) if type(exc) is ValueError else "unreadable or invalid JSON corpus"
        print(f"jev-nbest-eval: {detail}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Evaluate a fixed, exact-phrase glossary rule on one saved decoder list."""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from hashlib import sha256
from pathlib import Path
from typing import Literal, TypedDict, cast

from . import moonshine_beams, nemo_beams
from ._nbest_io import exact_object, reject_duplicate_fields
from ._rank_baseline import RankOutcome, parse_references, read_jsonl, score
from .nbest_eval import Wer

SCHEMA = "jev-glossary-eval/v1"
GLOSSARY_SCHEMA = "jev-exact-glossary/v1"
GLOSSARY_MAX_BYTES = 16_384
Phrase = tuple[str, ...]
Lexicon = dict[int, set[Phrase]]
Adapter = Literal["nemo", "moonshine"]
Reason = Literal[
    "rank1_has_phrase", "no_glossary_match", "multiple_matching_alternates",
    "multiple_phrases_in_alternate", "promoted_single_phrase",
]


class Source(TypedDict):
    adapter: Adapter
    export_sha256: str


class Promotions(TypedDict):
    total: int
    improved: int
    worsened: int
    tied: int


class Outcome(TypedDict):
    utterance_id: str
    reference_words: int
    candidate_count: int
    selected_rank: int
    reason: Reason
    acoustic_top1_edits: int
    closed_set_oracle_edits: int
    glossary_edits: int


class Evaluation(TypedDict):
    schema: str
    source: Source
    references_sha256: str
    glossary_sha256: str
    utterances: int
    acoustic_top1: Wer
    closed_set_oracle: Wer
    glossary: Wer
    promotions: Promotions
    outcomes: list[Outcome]


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text.casefold())


def _base(char: str) -> bool:
    return char.isalnum() or char == "_"


def _token_spans(normalized: str) -> list[tuple[str, int, int]]:
    """Whole tokens with positions, retaining attached marks and apostrophes."""
    spans: list[tuple[str, int, int]] = []
    start: int | None = None
    for i, char in enumerate(normalized):
        if (_base(char)
                or start is not None and unicodedata.category(char).startswith("M")
                or char in "'’" and start is not None and i + 1 < len(normalized) and _base(normalized[i + 1])):
            if start is None:
                start = i
        elif start is not None:
            spans.append((normalized[start:i], start, i))
            start = None
    if start is not None:
        spans.append((normalized[start:], start, len(normalized)))
    return spans


def read_glossary(path: Path) -> tuple[Lexicon, str]:
    if not path.is_file():
        raise ValueError("expected a regular glossary JSON file")
    with path.open("rb") as stream:
        raw = stream.read(GLOSSARY_MAX_BYTES + 1)
    if len(raw) > GLOSSARY_MAX_BYTES:
        raise ValueError("glossary exceeds 16 KiB")
    try:
        value: object = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_fields)
    except (ValueError, RecursionError) as exc:
        raise ValueError("invalid or duplicate-field glossary JSON") from exc
    record = exact_object(value, {"schema", "phrases"}, "glossary")
    items = record["phrases"]
    if record["schema"] != GLOSSARY_SCHEMA or not isinstance(items, list):
        raise ValueError("expected jev-exact-glossary/v1 and a phrases array")
    phrases = cast(list[object], items)
    if not 1 <= len(phrases) <= 64:
        raise ValueError("glossary must contain 1 to 64 phrases")
    lexicon: Lexicon = {}
    for index, phrase in enumerate(phrases, 1):
        if not isinstance(phrase, str) or not (0 < len(phrase) <= 96 and phrase.isprintable()):
            raise ValueError(f"glossary phrase {index}: expected 1 to 96 printable characters")
        normalized = _fold(phrase)
        tokens = tuple(word for word, _, _ in _token_spans(normalized))
        if not 1 <= len(tokens) <= 8 or " ".join(tokens) != " ".join(normalized.split()):
            raise ValueError(f"glossary phrase {index}: expected 1 to 8 whitespace-separated whole words")
        group = lexicon.setdefault(len(tokens), set())
        if tokens in group:
            raise ValueError(f"glossary phrase {index}: duplicate after normalization")
        group.add(tokens)
    return lexicon, sha256(raw).hexdigest()


def phrase_matches(text: str, lexicon: Lexicon) -> set[Phrase]:
    """Find distinct exact normalized phrases, not occurrences or aligned edits."""
    normalized = _fold(text)
    spans = _token_spans(normalized)
    words = [word for word, _, _ in spans]
    adjacent = [normalized[left[2]:right[1]].isspace()
                for left, right in zip(spans[:-1], spans[1:], strict=True)]
    return {window for length, allowed in lexicon.items() for i in range(len(words) - length + 1)
            if (window := tuple(words[i:i + length])) in allowed and all(adjacent[i:i + length - 1])}


def choose(candidates: list[str], lexicon: Lexicon) -> tuple[int, Reason]:
    """Return original 1-based rank; consult no reference or score."""
    if phrase_matches(candidates[0], lexicon):
        return 1, "rank1_has_phrase"
    matching = [(rank, hits) for rank, text in enumerate(candidates[1:], 2) if (hits := phrase_matches(text, lexicon))]
    if not matching:
        return 1, "no_glossary_match"
    if len(matching) != 1:
        return 1, "multiple_matching_alternates"
    rank, hits = matching[0]
    if len(hits) != 1:
        return 1, "multiple_phrases_in_alternate"
    return rank, "promoted_single_phrase"


def _input_error(label: str, error: Exception) -> ValueError:
    return ValueError(f"{label}: {str(error) if type(error) is ValueError else 'unreadable input'}")


def read_saved(adapter: Adapter, path: Path) -> tuple[list[tuple[str, list[str]]], Source]:
    try:
        rows, digest = read_jsonl(path)
        if adapter == "nemo":
            ranked = [(row["utterance_id"], [item["text"] for item in row["beams"]])
                      for row in nemo_beams.parse_manifest(rows)]
        else:
            _, utterances = moonshine_beams.parse_export(rows, digest)
            moonshine_beams.require_complete_beams(utterances)
            ranked = [(row["utterance_id"], [item["text"] for item in row["sequences"]]) for row in utterances]
        return sorted(ranked), {"adapter": adapter, "export_sha256": digest}
    except (OSError, ValueError) as exc:
        raise _input_error("Candidate export", exc) from exc

def read_reviewed_references(path: Path) -> tuple[dict[str, tuple[str, ...]], str]:
    try:
        rows, digest = read_jsonl(path)
        return parse_references(rows), digest
    except (OSError, ValueError) as exc:
        raise _input_error("References", exc) from exc


def score_policy(
    ranked: list[tuple[str, list[str]]],
    refs: dict[str, tuple[str, ...]],
    lexicon: Lexicon,
    baseline: list[RankOutcome],
) -> tuple[Wer, Promotions, list[Outcome]]:
    decisions = [choose(candidates, lexicon) for _, candidates in ranked]
    selected = [(key, [candidates[rank - 1]])
                for (key, candidates), (rank, _) in zip(ranked, decisions, strict=True)]
    policy, _, scored = score(selected, refs)
    movements: Promotions = {"total": 0, "improved": 0, "worsened": 0, "tied": 0}
    outcomes: list[Outcome] = []
    for (key, candidates), (rank, reason), previous, choice in zip(ranked, decisions, baseline, scored, strict=True):
        before, after = previous["acoustic_top1_edits"], choice["acoustic_top1_edits"]
        if rank > 1:
            movements["total"] += 1
            if after < before:
                movements["improved"] += 1
            elif after > before:
                movements["worsened"] += 1
            else:
                movements["tied"] += 1
        outcomes.append({
            "utterance_id": key, "reference_words": previous["reference_words"], "candidate_count": len(candidates),
            "selected_rank": rank, "reason": reason, "acoustic_top1_edits": before,
            "closed_set_oracle_edits": previous["closed_set_oracle_edits"], "glossary_edits": after,
        })
    return policy, movements, outcomes


def evaluate(adapter: Adapter, export: Path, references: Path, glossary: Path) -> Evaluation:
    ranked, source = read_saved(adapter, export)
    try:
        lexicon, glossary_digest = read_glossary(glossary)
    except (OSError, ValueError) as exc:
        raise _input_error("Glossary", exc) from exc
    refs, ref_digest = read_reviewed_references(references)
    top, oracle, baseline = score(ranked, refs)
    policy, movements, outcomes = score_policy(ranked, refs, lexicon, baseline)
    return {
        "schema": SCHEMA, "source": source, "references_sha256": ref_digest,
        "glossary_sha256": glossary_digest, "utterances": len(ranked), "acoustic_top1": top,
        "closed_set_oracle": oracle, "glossary": policy, "promotions": movements, "outcomes": outcomes,
    }


def main() -> int:
    description = "Apply a deterministic exact whole-token glossary rule to saved decoder candidates; no model."
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    arms = parser.add_mutually_exclusive_group(required=True)
    arms.add_argument("--nemo", type=Path, help="one saved NeMo JSONL export")
    arms.add_argument("--moonshine", type=Path, help="one saved Moonshine JSONL export with declared EOS")
    parser.add_argument("--references", required=True, type=Path,
                        help="separate exact-cohort reviewed references JSONL")
    parser.add_argument("--glossary", required=True, type=Path, help="separate reviewed exact-phrase glossary JSON")
    args = parser.parse_args()
    try:
        report = (evaluate("nemo", args.nemo, args.references, args.glossary) if args.nemo is not None
                  else evaluate("moonshine", args.moonshine, args.references, args.glossary))
    except ValueError as exc:
        print(f"jev-glossary-eval: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

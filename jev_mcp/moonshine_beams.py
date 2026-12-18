"""Inspect already exported Moonshine beam sequences from Transformers 4.57.6."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Literal, TypedDict, cast

from ._nbest_io import exact_object
from ._rank_baseline import parse_references, read_jsonl, score, utterance_id

EXPORT = "jev-moonshine-export/v1"
VERSION = "4.57.6"
MODELS = {
    "UsefulSensors/moonshine-base", "UsefulSensors/moonshine-tiny",
    "moonshine-ai/moonshine-base", "moonshine-ai/moonshine-tiny",
}
FIELDS = {
    "schema", "utterance_id", "transformers_version", "model_id", "length_penalty",
    "num_return_sequences", "decoded_sequences", "sequences_scores", "completion",
}
Completion = Literal["eos", "length_limit", "unknown"]


class RankedSequence(TypedDict):
    id: str
    rank: int
    text: str
    sequence_score: int | float
    completion: Completion


class Utterance(TypedDict):
    utterance_id: str
    source_line: int
    sequences: list[RankedSequence]


class Provenance(TypedDict):
    declared_transformers_version: str
    declared_model_id: str
    declared_length_penalty: int | float
    export_sha256: str


def _number(value: object) -> int | float:
    if type(value) is int and -(2**63) <= value < 2**63:
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise ValueError("length penalty and sequence scores must be finite numbers, not flags or strings")


def _array(value: object, size: int) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("decoded_sequences, sequences_scores and completion must be arrays")
    values = cast(list[object], value)
    if len(values) != size:
        raise ValueError("all sequence arrays must match num_return_sequences")
    return values


def _candidate(rank: int, text: object, raw: object, end: object) -> RankedSequence:
    if not isinstance(text, str) or len(text) > 240 or (text and not text.isprintable()):
        raise ValueError("decoded text must be printable and at most 240 characters")
    score_value = _number(raw)
    if score_value <= -1e9:
        raise ValueError("unfilled/sentinel-range sequence score; inspect the export")
    if end not in ("eos", "length_limit", "unknown"):
        raise ValueError("slot completion must be eos, length_limit or unknown; unfilled slots are unsupported")
    return {"id": f"h{rank}", "rank": rank, "text": text, "sequence_score": score_value,
            "completion": end}


def parse_export(rows: list[tuple[int, dict[str, object]]], digest: str) -> tuple[Provenance, list[Utterance]]:
    utterances: list[Utterance] = []
    seen: set[str] = set()
    provenance: Provenance | None = None
    for line, record in rows:
        try:
            row = exact_object(record, FIELDS, "Moonshine export")
            model = row["model_id"]
            if row["schema"] != EXPORT or row["transformers_version"] != VERSION:
                raise ValueError("expected jev-moonshine-export/v1 from declared Transformers 4.57.6")
            if not isinstance(model, str) or model not in MODELS:
                raise ValueError("expected a supported Moonshine base or tiny model ID")
            origin: Provenance = {
                "declared_transformers_version": VERSION,
                "declared_model_id": model,
                "declared_length_penalty": _number(row["length_penalty"]),
                "export_sha256": digest,
            }
            if provenance is not None and origin != provenance:
                raise ValueError("model and length penalty must agree across the export")
            provenance = origin
            ident = utterance_id(row["utterance_id"], seen)
            size = row["num_return_sequences"]
            if type(size) is not int or not 1 <= size <= 32:
                raise ValueError("num_return_sequences must be an integer from 1 to 32")
            texts, scores, endings = (_array(row[key], size) for key in
                                      ("decoded_sequences", "sequences_scores", "completion"))
            aligned = zip(texts, scores, endings, strict=True)
            candidates = [_candidate(rank, text, raw, end) for rank, (text, raw, end) in enumerate(aligned, 1)]
            neighbors = zip(candidates[:-1], candidates[1:], strict=True)
            if any(a["sequence_score"] < b["sequence_score"] for a, b in neighbors):
                raise ValueError("sequence scores increase in producer order; no re-ranking is performed")
        except ValueError as exc:
            raise ValueError(f"export line {line}: {exc}") from exc
        utterances.append({"utterance_id": ident, "source_line": line, "sequences": candidates})
    if provenance is None:
        raise ValueError("export has no records")
    return provenance, utterances


def require_complete_beams(rows: list[Utterance]) -> None:
    """Apply the complete-beam v1 rule without dropping any utterances."""
    blocked = sum(any(candidate["completion"] != "eos" for candidate in row["sequences"]) for row in rows)
    if blocked:
        raise ValueError(f"{blocked} utterance(s) have non-EOS/unknown slots; no complete-beam v1 baseline")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("export", type=Path, help="already exported Moonshine JSONL; no audio or model")
    parser.add_argument("--references", type=Path, help="separate local reference JSONL for counts-only WER")
    args = parser.parse_args()
    try:
        source, rows = parse_export(*read_jsonl(args.export))
        result: dict[str, object]
        if args.references is None:
            result = {"schema": "jev-moonshine-beams/v1", "source": source, "utterances": rows}
        else:
            require_complete_beams(rows)
            reference_rows, reference_digest = read_jsonl(args.references)
            ranked = [(row["utterance_id"], [candidate["text"] for candidate in row["sequences"]]) for row in rows]
            top, oracle, outcomes = score(ranked, parse_references(reference_rows))
            result = {
                "schema": "jev-moonshine-baseline/v1", "source": source, "references_sha256": reference_digest,
                "utterances": len(rows), "acoustic_top1": top, "closed_set_oracle": oracle, "outcomes": outcomes,
            }
    except (OSError, ValueError) as exc:
        error = str(exc) if type(exc) is ValueError else "unreadable input"
        print(f"jev-moonshine-beams: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

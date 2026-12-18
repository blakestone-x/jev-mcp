"""Inspect stored NeMo N-best manifests without running a decoder or Jev."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import TypedDict, cast

from ._rank_baseline import parse_references, read_jsonl, score, utterance_id

MAX_BEAMS = 32
READER_CONTRACT = "nemo-v2.7.3-write_transcription"


class Beam(TypedDict):
    id: str
    rank: int
    text: str
    raw_score: int | float


class Utterance(TypedDict):
    utterance_id: str
    source_line: int
    beams: list[Beam]


class Provenance(TypedDict):
    reader_contract: str
    beams_sha256: str


def _beam(value: object, rank: int) -> Beam:
    if not isinstance(value, list):
        raise ValueError("each beam must be [text, raw_score]")
    pair = cast(list[object], value)
    if len(pair) != 2:
        raise ValueError("each beam must be [text, raw_score]")
    text, score = pair
    if not isinstance(text, str) or len(text) > 240 or (text and not text.isprintable()):
        raise ValueError("beam text must be printable and at most 240 characters")
    if not (type(score) is int and -(2**63) <= score < 2**63 or type(score) is float and math.isfinite(score)):
        raise ValueError("raw score must be a finite number (no quoted numbers or flags)")
    return {"id": f"h{rank}", "rank": rank, "text": text, "raw_score": score}


def parse_manifest(rows: list[tuple[int, dict[str, object]]]) -> list[Utterance]:
    utterances: list[Utterance] = []
    found: set[str] = set()
    for line, record in rows:
        try:
            ident = utterance_id(record.get("utterance_id"), found)
            raw = record.get("beams")
            if not isinstance(raw, list):
                raise ValueError("missing beams array; outputs with only pred_text are unsupported")
            items = cast(list[object], raw)
            if not 1 <= len(items) <= MAX_BEAMS:
                raise ValueError(f"expected 1 to {MAX_BEAMS} beams; no truncation is performed")
            beams = [_beam(item, rank) for rank, item in enumerate(items, 1)]
            if record.get("pred_text") != beams[0]["text"] or any(k.startswith("pred_text_") for k in record):
                raise ValueError("expected unprefixed pred_text matching beam 1; append mode is unsupported")
        except ValueError as exc:
            raise ValueError(f"manifest line {line}: {exc}") from exc
        utterances.append({"utterance_id": ident, "source_line": line, "beams": beams})
    return utterances


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("manifest", type=Path, help="local NeMo non-append JSONL with an explicit utterance_id per row")
    parser.add_argument("--references", type=Path,
                        help="join an exact separate JSONL reference manifest and score ranks")
    args = parser.parse_args()
    try:
        rows, digest = read_jsonl(args.manifest)
        utterances = parse_manifest(rows)
        source: Provenance = {"reader_contract": READER_CONTRACT, "beams_sha256": digest}
        result: dict[str, object]
        if args.references is None:
            result = {"schema": "jev-nemo-beams/v1", "source": source, "utterances": utterances}
        else:
            reference_rows, reference_digest = read_jsonl(args.references)
            ranked = [(row["utterance_id"], [beam["text"] for beam in row["beams"]]) for row in utterances]
            top, oracle, outcomes = score(ranked, parse_references(reference_rows))
            result = {
                "schema": "jev-nemo-baseline/v1", "source": source, "references_sha256": reference_digest,
                "utterances": len(utterances), "acoustic_top1": top, "closed_set_oracle": oracle,
                "outcomes": outcomes,
            }
    except (OSError, ValueError) as exc:
        # Don't echo source paths, raw metadata, decoder text, or references.
        error = str(exc) if type(exc) is ValueError else "unreadable input"
        print(f"jev-nemo-beams: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

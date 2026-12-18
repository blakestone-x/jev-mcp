"""Inspect stored NeMo N-best manifests without running a decoder or Jev."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from hashlib import sha256
from pathlib import Path
from typing import TypedDict, cast

from ._nbest_io import exact_object, reject_duplicate_fields
from .nbest_eval import Wer, distance, wer, words

MAX_BYTES = 262_144
MAX_LINE_BYTES = 16_384
MAX_ROWS = 128
MAX_BEAMS = 32
READER_CONTRACT = "nemo-v2.7.3-write_transcription"
OPAQUE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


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


class RankOutcome(TypedDict):
    utterance_id: str
    reference_words: int
    acoustic_top1_edits: int
    closed_set_oracle_edits: int


def _reject_constant(_value: str) -> object:
    raise ValueError("non-finite numbers are not valid JSON here")


def read_jsonl(path: Path) -> tuple[list[tuple[int, dict[str, object]]], str]:
    if not path.is_file():
        raise ValueError("expected a regular JSONL file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("JSONL exceeds 256 KiB")
    rows: list[tuple[int, dict[str, object]]] = []
    lines = raw.split(b"\n")
    if lines[-1] == b"":
        lines.pop()  # Permit the final newline, but not blank physical records.
    for number, line in enumerate(lines, 1):
        if len(line) > MAX_LINE_BYTES:
            raise ValueError(f"line {number}: exceeds 16 KiB")
        if not line.strip():
            raise ValueError(f"line {number}: blank JSONL records are unsupported")
        try:
            record: object = json.loads(line.decode("utf-8"), object_pairs_hook=reject_duplicate_fields,
                                        parse_constant=_reject_constant)
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"line {number}: invalid JSON object or duplicate key") from exc
        if not isinstance(record, dict):
            raise ValueError(f"line {number}: expected an object")
        rows.append((number, cast(dict[str, object], record)))
        if len(rows) > MAX_ROWS:
            raise ValueError(f"JSONL exceeds {MAX_ROWS} records")
    if not rows:
        raise ValueError("JSONL has no records")
    return rows, sha256(raw).hexdigest()


def _identifier(value: object, found: set[str]) -> str:
    if not isinstance(value, str) or OPAQUE_ID.fullmatch(value) is None or value in found:
        raise ValueError("missing, invalid or duplicate utterance_id")
    found.add(value)
    return value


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
            ident = _identifier(record.get("utterance_id"), found)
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


def parse_references(rows: list[tuple[int, dict[str, object]]]) -> dict[str, tuple[str, ...]]:
    found: set[str] = set()
    references: dict[str, tuple[str, ...]] = {}
    for line, raw in rows:
        try:
            row = exact_object(raw, {"utterance_id", "reference"}, "reference")
            ident = _identifier(row["utterance_id"], found)
            reference = row["reference"]
            if not isinstance(reference, str) or not (0 < len(reference) <= 500 and reference.isprintable()):
                raise ValueError("reference must be printable and at most 500 characters")
            tokens = words(reference)
            if not tokens:
                raise ValueError("reference must have at least one word")
        except ValueError as exc:
            raise ValueError(f"reference line {line}: {exc}") from exc
        references[ident] = tokens
    return references


def score(utterances: list[Utterance], refs: dict[str, tuple[str, ...]]) -> tuple[Wer, Wer, list[RankOutcome]]:
    ids = {row["utterance_id"] for row in utterances}
    missing, extra = ids - refs.keys(), refs.keys() - ids
    if missing or extra:
        raise ValueError(f"reference join is not exact: {len(missing)} missing IDs, {len(extra)} extra IDs")
    report: list[RankOutcome] = []
    total = top = oracle = 0
    for row in utterances:
        ident = row["utterance_id"]
        expected = refs[ident]
        edits = [distance(expected, words(beam["text"])) for beam in row["beams"]]
        size = len(expected)
        total += size
        top += edits[0]
        oracle += min(edits)
        report.append({
            "utterance_id": ident, "reference_words": size,
            "acoustic_top1_edits": edits[0], "closed_set_oracle_edits": min(edits),
        })
    return wer(top, total), wer(oracle, total), report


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
            top, oracle, outcomes = score(utterances, parse_references(reference_rows))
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

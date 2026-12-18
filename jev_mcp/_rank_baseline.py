"""Bounded local JSONL and rank-only WER shared by decoder adapters."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path
from typing import TypedDict, cast

from ._nbest_io import exact_object, reject_duplicate_fields
from .nbest_eval import Wer, distance, wer, words

MAX_BYTES = 262_144
MAX_LINE_BYTES = 16_384
MAX_ROWS = 128
OPAQUE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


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
        return parse_jsonl(stream.read(MAX_BYTES + 1))


def parse_jsonl(raw: bytes) -> tuple[list[tuple[int, dict[str, object]]], str]:
    """Parse and fingerprint the same bounded snapshot."""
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


def utterance_id(value: object, found: set[str]) -> str:
    if not isinstance(value, str) or OPAQUE_ID.fullmatch(value) is None or value in found:
        raise ValueError("missing, invalid or duplicate utterance_id")
    found.add(value)
    return value


def parse_references(rows: list[tuple[int, dict[str, object]]]) -> dict[str, tuple[str, ...]]:
    found: set[str] = set()
    references: dict[str, tuple[str, ...]] = {}
    for line, raw in rows:
        try:
            row = exact_object(raw, {"utterance_id", "reference"}, "reference")
            ident = utterance_id(row["utterance_id"], found)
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


def score(
    utterances: Sequence[tuple[str, Sequence[str]]], refs: dict[str, tuple[str, ...]],
) -> tuple[Wer, Wer, list[RankOutcome]]:
    ids = {ident for ident, _ in utterances}
    missing, extra = ids - refs.keys(), refs.keys() - ids
    if missing or extra:
        raise ValueError(f"reference join is not exact: {len(missing)} missing IDs, {len(extra)} extra IDs")
    report: list[RankOutcome] = []
    total = top = oracle = 0
    for ident, hypotheses in utterances:
        expected = refs[ident]
        edits = [distance(expected, words(text)) for text in hypotheses]
        size = len(expected)
        total += size
        top += edits[0]
        oracle += min(edits)
        report.append({
            "utterance_id": ident, "reference_words": size,
            "acoustic_top1_edits": edits[0], "closed_set_oracle_edits": min(edits),
        })
    return wer(top, total), wer(oracle, total), report

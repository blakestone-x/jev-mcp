"""Shared bounded decoder slice assignment parsing and exact coverage check."""
from __future__ import annotations

from collections.abc import Set
from pathlib import Path
from typing import NamedTuple

from ._nbest_io import exact_object
from ._rank_baseline import OPAQUE_ID, read_jsonl, utterance_id

MAX_SLICES = 16


class SliceManifest(NamedTuple):
    assignments: dict[str, str]
    digest: str

    def check_cohort(self, expected: Set[str]) -> None:
        missing = expected - self.assignments.keys()
        extra = self.assignments.keys() - expected
        if missing or extra:
            raise ValueError(
                f"slice manifest must partition the exact paired cohort: {len(missing)} missing, {len(extra)} extra"
            )


def read_slice_manifest(path: Path) -> SliceManifest:
    try:
        rows, digest = read_jsonl(path)
    except (OSError, ValueError) as exc:
        detail = str(exc) if isinstance(exc, ValueError) else "could not read input"
        raise ValueError(f"Slice manifest: {detail}") from None
    assignments: dict[str, str] = {}
    seen: set[str] = set()
    for line, row in rows:
        try:
            record = exact_object(row, {"utterance_id", "slice"}, "slice row")
            ident = utterance_id(record["utterance_id"], seen)
            name = record["slice"]
            if not isinstance(name, str) or OPAQUE_ID.fullmatch(name) is None:
                raise ValueError("expected an opaque slice identifier")
        except ValueError as exc:
            raise ValueError(f"slice manifest line {line}: {exc}") from None
        assignments[ident] = name

    if len(set(assignments.values())) > MAX_SLICES:
        raise ValueError(f"slice manifest exceeds {MAX_SLICES} distinct slices")
    return SliceManifest(assignments, digest)

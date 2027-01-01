"""Bounded local inputs for field and caller audits."""

from itertools import combinations
from pathlib import Path

from ._field_recording import project_recordings
from ._rank_baseline import MAX_BYTES
from .choice_capture import parse_document, read_capture_input


def read_object(path: Path, label: str) -> dict[str, object]:
    raw = read_capture_input(path, label, limit=MAX_BYTES)
    return parse_document(raw, label, limit=MAX_BYTES)


def read_recordings(expected: dict[str, object], paths: list[list[Path]]) -> dict[str, object]:
    # Identical answers are possible, but one file cannot stand in for two calls.
    results = [result for _, result in paths]
    if any(a.samefile(b) for a, b in combinations(results, 2)):
        raise ValueError("repeated result file")
    pairs = [(read_object(args, "arguments"), read_object(result, "result")) for args, result in paths]
    return project_recordings(expected, pairs)

"""Compare recorded top picks on a caller-reviewed non-speech cohort, not the audio itself."""

import json
from pathlib import Path
from typing import cast

from ._nbest_io import exact_object
from ._rank_baseline import MAX_LINE_BYTES, MAX_ROWS, read_jsonl, utterance_id
from .choice_capture import read_capture_input
from .nbest_eval import words
from .nemo_beams import parse_manifest


def _reviewed_ids(path: Path) -> set[str]:
    raw = read_capture_input(path, "reviewed IDs")
    if len(raw) > MAX_LINE_BYTES:
        raise ValueError("reviewed IDs exceed 16 KiB")
    try:
        value: object = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("expected UTF-8 JSON for reviewed IDs") from None
    if not isinstance(value, list) or not 1 <= len(cast(list[object], value)) <= MAX_ROWS:
        raise ValueError(f"expected an array of 1 to {MAX_ROWS} reviewed IDs")
    found: set[str] = set()
    for item in cast(list[object], value):
        utterance_id(item, found)
    return found


def _score(path: Path, reviewed: set[str]) -> tuple[dict[str, int], dict[str, str]]:
    rows, _ = read_jsonl(path)
    for _, row in rows:
        exact_object(row, {"utterance_id", "pred_text", "beams"}, "non-speech manifest row")

    labels: dict[str, str] = {}
    inserted = 0
    for clip in parse_manifest(rows):
        # The NeMo reader checks pred_text against rank 1 and validates all other beams.
        text = clip["beams"][0]["text"]
        labels[clip["utterance_id"]] = "text" if text.strip() else "quiet"
        inserted += len(words(text))
    if labels.keys() != reviewed:
        raise ValueError("manifest must match the reviewed non-speech cohort exactly")
    return {"text_clips": sum(label == "text" for label in labels.values()), "inserted_words": inserted}, labels


def compare(
    reviewed: Path,
    baseline: Path,
    candidate: Path,
) -> tuple[dict[str, object], list[dict[str, str]]]:
    """Return counts separately from the optional identity-bearing Decision Delta rows."""
    ids = _reviewed_ids(reviewed)
    before, a = _score(baseline, ids)
    after, b = _score(candidate, ids)
    pairs = [{"id": key, "baseline": a[key], "candidate": b[key]} for key in sorted(ids)]
    return {
        "schema": "jev-nonspeech/v1",
        "clips": len(ids),
        "baseline": before,
        "candidate": after,
        "quiet_to_text": sum(a[key] == "quiet" and b[key] == "text" for key in ids),
        "text_to_quiet": sum(a[key] == "text" and b[key] == "quiet" for key in ids),
    }, pairs

"""Compare supplied decoder windows on reviewed speech, not the surrounding silence."""

from pathlib import Path
from typing import cast

from ._nbest_io import exact_object
from ._rank_baseline import read_jsonl, utterance_id

_Windows = list[tuple[int, int]]
_FIELDS = {"utterance_id", "duration_ms", "speech_ms", "baseline_ms", "candidate_ms"}


def _windows(value: object, duration: int) -> _Windows:
    if not isinstance(value, list):
        raise ValueError("expected an array of windows")
    windows: _Windows = []
    previous_end = 0
    for item in cast(list[object], value):
        if not isinstance(item, list) or len(cast(list[object], item)) != 2:
            raise ValueError("expected a window start and end")
        start, end = cast(list[object], item)
        if type(start) is not int or type(end) is not int or not previous_end <= start < end <= duration:
            raise ValueError("expected ordered, disjoint windows within the clip")
        windows.append((start, end))
        previous_end = end
    return windows


def _intersection(left: _Windows, right: _Windows) -> _Windows:
    """Walk two sorted lists of half-open intervals without expanding milliseconds."""
    common: _Windows = []
    i = j = 0
    while i < len(left) and j < len(right):
        a, b = left[i]
        c, d = right[j]
        start, end = max(a, c), min(b, d)
        if start < end:
            common.append((start, end))
        if b <= d:
            i += 1
        if d <= b:
            j += 1
    return common


def _length(windows: _Windows) -> int:
    return sum(end - start for start, end in windows)


def _tally(counts: dict[str, int], reviewed: int, kept: int, blank: bool) -> None:
    counts["missed_ms"] += reviewed - kept
    category = "full_clips" if kept == reviewed else "partial_clips" if kept else "missed_clips"
    counts[category] += 1
    if blank:
        counts["blank_" + category] += 1


def summarize_windows(
    path: Path, speech_ids: set[str], baseline_blanks: set[str], candidate_blanks: set[str],
) -> dict[str, object]:
    """Count reviewed speech coverage and blank outputs on the exact same clips."""
    if not baseline_blanks <= speech_ids or not candidate_blanks <= speech_ids:
        raise ValueError("blank clips must belong to the speech cohort")
    baseline = {
        "missed_ms": 0, "full_clips": 0, "partial_clips": 0, "missed_clips": 0,
        "blank_full_clips": 0, "blank_partial_clips": 0, "blank_missed_clips": 0,
    }
    candidate = baseline.copy()
    reviewed = newly_missed = restored = 0
    seen: set[str] = set()
    rows, _ = read_jsonl(path)
    for _, raw in rows:
        row = exact_object(raw, _FIELDS, "speech window")
        key = utterance_id(row["utterance_id"], seen)
        duration = row["duration_ms"]
        if type(duration) is not int or not 1 <= duration <= 86_400_000:
            raise ValueError("invalid clip duration")
        speech = _windows(row["speech_ms"], duration)
        if not speech:
            raise ValueError("expected reviewed speech in every clip")
        before = _intersection(speech, _windows(row["baseline_ms"], duration))
        after = _intersection(speech, _windows(row["candidate_ms"], duration))
        total, old, new = _length(speech), _length(before), _length(after)
        _tally(baseline, total, old, key in baseline_blanks)
        _tally(candidate, total, new, key in candidate_blanks)
        # Equal durations can cover different words. Compare the retained spans.
        shared = _length(_intersection(before, after))
        reviewed += total
        newly_missed += old - shared
        restored += new - shared
    if seen != speech_ids:
        raise ValueError("windows must match the speech cohort exactly")
    return {
        "reviewed_ms": reviewed, "baseline": baseline, "candidate": candidate,
        "newly_missed_ms": newly_missed, "restored_ms": restored,
    }

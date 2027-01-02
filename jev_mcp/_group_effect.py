"""Sensitivity of the observed edit gain to omitting one declared group."""

from pathlib import Path

from ._context_trial import ClipEdits
from ._nbest_io import exact_object
from ._rank_baseline import OPAQUE_ID, utterance_id
from .pair_audio import read_paired_input_rows


def summarize(edits: ClipEdits, assignments: dict[str, str]) -> dict[str, int]:
    """Subtract each group's contribution once, without rescoring the other clips."""
    if edits.keys() != assignments.keys():
        raise ValueError("group assignments must cover exactly the scored clips")
    gains: dict[str, int] = {}
    for key, (neutral, prior) in edits.items():
        group = assignments[key]
        gains[group] = gains.get(group, 0) + neutral - prior
    if len(gains) < 2:
        raise ValueError("expected at least two declared groups")

    total = sum(gains.values())
    remaining = [total - gain for gain in gains.values()]
    return {
        "edits_saved": total,
        "min_remaining": min(remaining),
        "max_remaining": max(remaining),
        "better": sum(value > 0 for value in remaining),
        "same": remaining.count(0),
        "worse": sum(value < 0 for value in remaining),
    }


def group_effect(path: Path, nemo: ClipEdits, moonshine: ClipEdits) -> dict[str, object]:
    rows, digest = read_paired_input_rows(path, "group input")
    seen: set[str] = set()
    assignments: dict[str, str] = {}
    for _, raw in rows:
        row = exact_object(raw, {"utterance_id", "group"}, "group row")
        key = utterance_id(row["utterance_id"], seen)
        group = row["group"]
        if not isinstance(group, str) or OPAQUE_ID.fullmatch(group) is None:
            raise ValueError("expected an opaque group identifier")
        assignments[key] = group

    return {
        "groups": len(set(assignments.values())),
        "groups_sha256": digest,
        "nemo": summarize(nemo, assignments),
        "moonshine": summarize(moonshine, assignments),
    }

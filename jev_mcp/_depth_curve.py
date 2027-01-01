"""Measure prefix oracle headroom without changing the saved cohort or candidate order."""

from pathlib import Path
from typing import TypedDict

from .decoder_compare import load_cohort
from .nbest_eval import distance, words


class _Point(TypedDict):
    at_k: int
    oracle_edits: int
    gained_edits: int


def _curve(
    arm: dict[str, list[str]], refs: dict[str, tuple[str, ...]], depth: int,
) -> list[_Point]:
    # Score each saved candidate once. An exhausted clip keeps its best edit
    # count in the total but contributes neither coverage nor additional gains.
    points: list[_Point] = [{"at_k": 0, "oracle_edits": 0, "gained_edits": 0} for _ in range(depth)]
    for key, candidates in arm.items():
        best = distance(refs[key], words(candidates[0]))
        points[0]["oracle_edits"] += best
        points[0]["at_k"] += 1
        for i, text in enumerate(candidates[1:], 1):
            edits = distance(refs[key], words(text))
            points[i]["at_k"] += 1
            points[i]["gained_edits"] += max(0, best - edits)
            best = min(best, edits)
    for i in range(1, depth):
        points[i]["oracle_edits"] = points[i - 1]["oracle_edits"] - points[i]["gained_edits"]
    return points


def depth_curve(nemo_path: Path, moonshine_path: Path, references_path: Path) -> dict[str, object]:
    """Report counts over the first min(k, available) ranks of every clip."""
    cohort = load_cohort(nemo_path, moonshine_path, references_path)
    sizes = [(len(cohort.nemo[key]), len(cohort.moonshine[key])) for key in cohort.refs]
    depth = max(max(pair) for pair in sizes)
    nemo = _curve(cohort.nemo, cohort.refs, depth)
    moonshine = _curve(cohort.moonshine, cohort.refs, depth)
    return {
        "schema": "jev-decoder-depth/v1",
        "source": cohort.source,
        "references_sha256": cohort.references_sha256,
        "utterances": len(cohort.refs),
        "reference_words": sum(map(len, cohort.refs.values())),
        "rows": [
            {
                "k": k, "nemo": nemo[k - 1], "moonshine": moonshine[k - 1],
                "both_at_k": sum(min(pair) >= k for pair in sizes),
            }
            for k in range(1, depth + 1)
        ],
    }

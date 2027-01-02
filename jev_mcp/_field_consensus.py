"""Compare top-ranked field choices with per-field unanimity across saved texts."""

from typing import TypedDict, cast

from ._field_support import build_request, evaluate
from ._nbest_io import exact_object


class _Capture(TypedDict):
    reply: dict[str, dict[str, dict[str, str]]]


def _cases(case: object, texts: list[str]) -> dict[str, dict[str, object]]:
    build_request(case)  # Validate the original review before replacing its transcript.
    if type(texts) is not list or not 2 <= len(texts) <= 32 or any(type(text) is not str for text in texts):
        raise ValueError("expected 2 to 32 candidate texts")
    if len(set(texts)) != len(texts):
        raise ValueError("candidate texts must be distinct")
    reviewed = cast(dict[str, object], case)
    return {f"h{i}": {**reviewed, "transcript": text} for i, text in enumerate(texts, 1)}


def requests_for(case: object, texts: list[str]) -> dict[str, object]:
    """Only a candidate transcript and blind questions reach each request."""
    return {key: build_request(candidate) for key, candidate in _cases(case, texts).items()}


def evaluate_consensus(case: object, texts: list[str], captures: dict[str, object]) -> dict[str, object]:
    candidates = _cases(case, texts)
    saved = exact_object(captures, set(candidates), "candidate captures")
    top_rows: list[dict[str, str]] = []
    choices: dict[str, set[str]] = {}
    for key, candidate in candidates.items():
        report = evaluate(candidate, saved[key])
        if key == "h1":
            top_rows = cast(list[dict[str, str]], report["rows"])
        # Compare actual choices, not outcomes: two different fills may both be wrong.
        for field, answer in cast(_Capture, saved[key])["reply"]["answers"].items():
            choices.setdefault(field, set()).add(answer["choice"])

    totals = {"disputed": 0, "wrong_avoided": 0, "unsupported_avoided": 0, "correct_withheld": 0}
    rows: list[dict[str, object]] = []
    for row in top_rows:
        field, top = row["field"], row["outcome"]
        disputed = len(choices[field]) > 1
        consensus = top
        if disputed:
            consensus = "missed" if row["support"] == "explicit" else "withheld"
            totals["disputed"] += 1
            totals["wrong_avoided"] += int(top == "wrong")
            totals["unsupported_avoided"] += int(top == "unsupported")
            totals["correct_withheld"] += int(top == "correct")
        rows.append({"field": field, "disputed": disputed, "top1": top, "consensus": consensus})
    return {"schema": "jev-field-consensus/v1", "candidates": len(texts), "rows": rows, "totals": totals}

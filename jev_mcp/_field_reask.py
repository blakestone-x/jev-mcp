"""Plan disputed questions and replay complete follow-up answers against stable facts."""

from typing import TypedDict, cast

from ._field_consensus import evaluate_consensus
from ._field_support import build_request, evaluate
from ._nbest_io import exact_object
from ._rank_baseline import utterance_id


class _Row(TypedDict):
    field: str
    disputed: bool
    top1: str


def _followup(key: str, case: object, fields: set[str], raw: object) -> dict[str, str]:
    data = exact_object(raw, {"schema", "utterance_id", "answers"}, "follow-up")
    if data["schema"] != "jev-field-followup/v1" or data["utterance_id"] != key:
        raise ValueError("invalid or mismatched follow-up")
    answers = exact_object(data["answers"], fields, "follow-up answers")
    # Use the existing field validator and scorer for every answer, even unasked ones.
    choices = {name: {"type": "choice", "choice": value} for name, value in answers.items()}
    report = evaluate(case, {
        "schema": "jev-field-capture/v1", "arguments": build_request(case),
        "reply": {"ok": True, "answers": choices},
    })
    rows = cast(list[dict[str, str]], report["rows"])
    if any(row["support"] != "explicit" for row in rows):
        raise ValueError("follow-up replay requires explicit support for every field")
    return {row["field"]: row["outcome"] for row in rows}


def reask(
    key: str, case: object, texts: list[str], captures: dict[str, object], followup: object | None = None,
) -> dict[str, object]:
    utterance_id(key, set())
    report = evaluate_consensus(case, texts, captures)
    rows = cast(list[_Row], report["rows"])
    disputed = [row["field"] for row in rows if row["disputed"]]
    if followup is None:
        return {"schema": "jev-field-plan/v1", "fields": disputed}

    fields = {row["field"] for row in rows}
    answers = _followup(key, case, fields, followup)

    def policy(asked: set[str]) -> dict[str, int]:
        counts = {"questions": len(asked), "correct": 0, "wrong": 0, "missed": 0, "recovered": 0, "lost": 0}
        for row in rows:
            name, before = row["field"], row["top1"]
            after = answers[name] if name in asked else before
            counts[after] += 1
            counts["recovered"] += int(before != "correct" and after == "correct")
            counts["lost"] += int(before == "correct" and after != "correct")
        return counts

    return {
        "schema": "jev-field-reask/v1", "fields": len(fields),
        "top1": policy(set()), "disputed_only": policy(set(disputed)), "ask_all": policy(fields),
    }

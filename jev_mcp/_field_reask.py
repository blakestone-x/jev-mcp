"""Plan disputed questions and replay full or partial follow-up answers against stable facts."""

from typing import TypedDict, cast

from ._field_consensus import evaluate_consensus
from ._field_support import build_request, evaluate
from ._nbest_io import exact_object
from ._rank_baseline import utterance_id


class _Row(TypedDict):
    field: str
    disputed: bool
    top1: str


def _rows(key: str, case: object, texts: list[str], captures: dict[str, object]) -> list[_Row]:
    utterance_id(key, set())
    return cast(list[_Row], evaluate_consensus(case, texts, captures)["rows"])


def _followup(
    key: str, case: object, fields: set[str], raw: object, *, partial: bool = False,
) -> dict[str, str]:
    data = exact_object(raw, {"schema", "utterance_id", "answers"}, "follow-up")
    schema = "jev-field-partial/v1" if partial else "jev-field-followup/v1"
    if data["schema"] != schema or data["utterance_id"] != key:
        raise ValueError("invalid or mismatched follow-up")
    answers = exact_object(data["answers"], fields, "follow-up answers")
    # Use the existing field validator and scorer for every answer, even unasked ones.
    choices = {name: {"type": "choice", "choice": value} for name, value in answers.items()}
    # The validator requires complete choices. Mask placeholders back to unknown
    # after scoring, keeping observed abstentions distinct from missing answers.
    unknown = {name for name, value in answers.items() if partial and value is None}
    for name in unknown:
        choices[name]["choice"] = "abstain"
    report = evaluate(case, {
        "schema": "jev-field-capture/v1", "arguments": build_request(case),
        "reply": {"ok": True, "answers": choices},
    })
    rows = cast(list[dict[str, str]], report["rows"])
    if any(row["support"] != "explicit" for row in rows):
        raise ValueError("follow-up replay requires explicit support for every field")
    return {row["field"]: "unknown" if row["field"] in unknown else row["outcome"] for row in rows}


def reask(
    key: str, case: object, texts: list[str], captures: dict[str, object], followup: object | None = None,
) -> dict[str, object]:
    rows = _rows(key, case, texts, captures)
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


def reask_bounds(
    key: str, case: object, texts: list[str], captures: dict[str, object], followup: object,
) -> dict[str, object]:
    """Bound correct field counts under all completions of unobserved answers."""
    rows = _rows(key, case, texts, captures)
    fields = {row["field"] for row in rows}
    answers = _followup(key, case, fields, followup, partial=True)

    def bounds(asked: set[str]) -> dict[str, int]:
        outcomes = [answers[row["field"]] if row["field"] in asked else row["top1"] for row in rows]
        correct, unknown = outcomes.count("correct"), outcomes.count("unknown")
        return {
            "questions": len(asked), "unknown": unknown,
            "correct_min": correct, "correct_max": correct + unknown,
        }

    disputed = bounds({row["field"] for row in rows if row["disputed"]})
    everything = bounds(fields)
    # Every disputed question is also asked by ask-all. Shared answers cancel,
    # so compare like endpoints: all unknowns correct, then all incorrect.
    return {
        "schema": "jev-field-bounds/v1", "fields": len(fields),
        "top1": bounds(set()), "disputed_only": disputed, "ask_all": everything,
        "disputed_minus_all": {
            "min": disputed["correct_max"] - everything["correct_max"],
            "max": disputed["correct_min"] - everything["correct_min"],
        },
    }

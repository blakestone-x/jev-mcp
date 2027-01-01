"""Validate saved jev_ask successes before discarding metadata for field replay."""

import math
from typing import cast

from ._nbest_io import exact_object


def _number(value: object) -> int | float:
    if type(value) is int and value >= 0:
        return value
    if type(value) is float and math.isfinite(value) and value >= 0:
        return value
    raise ValueError("expected a finite nonnegative number")


def _choice(raw: object, allowed: set[str]) -> dict[str, str]:
    answer = exact_object(raw, {"type", "choice", "confidence", "probabilities"}, "Choice answer")
    pick, probabilities = answer["choice"], answer["probabilities"]
    if answer["type"] != "choice" or not isinstance(pick, str) or pick not in allowed:
        raise ValueError("invalid Choice selection")
    if _number(answer["confidence"]) > 1 or not isinstance(probabilities, dict):
        raise ValueError("invalid Choice distribution")
    # Match jev_ask: sparse probabilities are valid, including an omitted winner.
    scores = {key: _number(p) for key, p in cast(dict[str, object], probabilities).items()}
    if not scores.keys() <= allowed or any(p > 1 for p in scores.values()):
        raise ValueError("invalid Choice probabilities")
    if pick in scores and any(p > scores[pick] for p in scores.values()):
        raise ValueError("Choice selection contradicted by probabilities")
    return {"type": "choice", "choice": pick}


def _project(arguments: dict[str, object], raw: object) -> dict[str, object]:
    result = exact_object(raw, {"ok", "model", "answers", "usage", "latency_ms"}, "jev_ask result")
    model = result["model"]
    if result["ok"] is not True or not isinstance(model, str) or not model.strip():
        raise ValueError("expected successful jev_ask result")
    _number(result["latency_ms"])
    usage = exact_object(result["usage"], {"input_tokens", "output_tokens", "est_cost_usd"}, "usage")
    for key in ("input_tokens", "output_tokens"):
        count = usage[key]
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("invalid token count")
    if usage["est_cost_usd"] is not None:
        if usage["input_tokens"] is None:
            raise ValueError("cost requires input token count")
        _number(usage["est_cost_usd"])

    questions = cast(dict[str, dict[str, object]], arguments["questions"])
    answers = exact_object(result["answers"], set(questions), "answers")
    projected = {
        key: _choice(answers[key], set(cast(dict[str, object], question["criteria"])))
        for key, question in questions.items()
    }
    return {
        "schema": "jev-field-capture/v1",
        "arguments": arguments,
        "reply": {"ok": True, "answers": projected},
    }


def project_recordings(
    expected: dict[str, object], pairs: list[tuple[dict[str, object], dict[str, object]]],
) -> dict[str, object]:
    """Join by the full blind request, never by file order or a supplied scenario label."""
    if not expected or len(pairs) != len(expected):
        raise ValueError("expected one recording per request")
    captures: dict[str, object] = {}
    for arguments, result in pairs:
        matches = [name for name, request in expected.items() if arguments == request]
        if len(matches) != 1 or matches[0] in captures:
            raise ValueError("unknown, ambiguous or repeated request")
        name = matches[0]
        captures[name] = _project(cast(dict[str, object], expected[name]), result)
    return {name: captures[name] for name in expected}

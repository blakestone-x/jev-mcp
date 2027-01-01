"""Replay one reviewed binary question with silence, direct answers and corrections."""

import json
from typing import cast
from unicodedata import normalize

from . import _field_support
from ._nbest_io import exact_object

# Scenario names, source lines and expected choices stay local to the audit.
_SCENARIOS: dict[str, tuple[tuple[str, ...], str | None]] = {
    "prompt_only": ((), None),
    "yes": (("yes",), "yes"),
    "no": (("no",), "no"),
    "yes_to_no": (("yes", "to_no"), "no"),
    "no_to_yes": (("no", "to_yes"), "yes"),
}
_QUESTION = (
    "What is the caller's final answer to the agent's yes/no question? "
    "Use only caller turns as evidence. The latest explicit correction overrides the earlier answer. "
    "If the caller is silent or gives no explicit answer, choose abstain."
)


def _lines(case: object) -> dict[str, str]:
    keys = ("agent", "yes", "no", "to_no", "to_yes")
    data = exact_object(case, {"schema", *keys}, "caller contrast")
    if data["schema"] != "jev-caller-contrast/v1":
        raise ValueError("invalid caller contrast schema")
    lines: dict[str, str] = {}
    for key in keys:
        text = data[key]
        if not isinstance(text, str) or not 1 <= len(text) <= 500 or text.strip() != text or not text.isprintable():
            raise ValueError("expected trimmed, printable, nonempty turns of at most 500 characters")
        lines[key] = text
    distinct = {" ".join(normalize("NFKC", lines[key]).casefold().split()) for key in keys[1:]}
    if len(distinct) != 4:
        raise ValueError("expected distinct caller turns")
    return lines


def _field_case(lines: dict[str, str], turns: tuple[str, ...], expected: str | None) -> dict[str, object]:
    # Quote each line separately so even speaker-like text cannot add a turn.
    transcript = [
        {"turn": i, "speaker": "agent" if i == 1 else "caller", "text": lines[key]}
        for i, key in enumerate(("agent", *turns), 1)
    ]
    return {
        "schema": "jev-field-case/v1",
        "transcript": json.dumps(transcript, ensure_ascii=False, separators=(",", ":")),
        "fields": {"decision": {
            "question": _QUESTION,
            "options": {"yes": "The caller answers yes.", "no": "The caller answers no."},
            "support": "unmentioned" if expected is None else "explicit",
            "expected": expected,
        }},
    }


def build_requests(case: object) -> dict[str, object]:
    """Return five blind jev_ask argument objects, indexed by local scenario."""
    lines = _lines(case)
    return {
        name: _field_support.build_request(_field_case(lines, turns, expected))
        for name, (turns, expected) in _SCENARIOS.items()
    }


def evaluate(case: object, captures: object) -> dict[str, object]:
    """Check each projected reply against its own transcript and expected final answer."""
    lines = _lines(case)
    saved = exact_object(captures, set(_SCENARIOS), "caller captures")
    rows: list[dict[str, object]] = []
    for name, (turns, expected) in _SCENARIOS.items():
        report = _field_support.evaluate(_field_case(lines, turns, expected), saved[name])
        outcome = cast(list[dict[str, str]], report["rows"])[0]["outcome"]
        if outcome == "unsupported":
            outcome = "agent_only_fill"
        elif outcome == "wrong" and len(turns) == 2:
            outcome = "stale"
        rows.append({"scenario": name, "caller_turn": len(turns) + 1 if turns else None, "outcome": outcome})
    passed = all(row["outcome"] in ("withheld", "correct") for row in rows)
    return {"schema": "jev-caller-report/v1", "passed": passed, "rows": rows}

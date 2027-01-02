"""Audit one reviewed correction and any collateral changes to the other fields."""

from typing import TypedDict, cast

from ._field_support import evaluate


class _Case(TypedDict):
    transcript: str
    fields: dict[str, dict[str, object]]


class _Capture(TypedDict):
    reply: dict[str, dict[str, dict[str, str]]]


def _outcomes(case: object, capture: object) -> dict[str, str]:
    rows = cast(list[dict[str, str]], evaluate(case, capture)["rows"])
    return {row["field"]: row["outcome"] for row in rows}


def _revision(before: _Case, after: _Case) -> str:
    prefix = before["transcript"] + " "
    text = after["transcript"]
    if not text.startswith(prefix) or not text[len(prefix):].strip():
        raise ValueError("expected an appended correction")
    fields = before["fields"]
    if len(fields) < 2 or fields.keys() != after["fields"].keys():
        raise ValueError("expected the same two or more fields")
    changed: list[str] = []
    for key, old in fields.items():
        new = after["fields"][key]
        if any(old[name] != new[name] for name in ("question", "options", "support")):
            raise ValueError("field definition changed")
        # Both cases passed evaluate: only explicit fields can have non-null expectations.
        if old["expected"] != new["expected"]:
            changed.append(key)
    if len(changed) != 1:
        raise ValueError("expected exactly one revised answer")
    return changed[0]


def _stable_effect(old: str, new: str) -> str:
    if old == "withheld":
        return "withheld" if new == "withheld" else "new_fill"
    if old == "unsupported":
        return "cleared" if new == "withheld" else "persisting_fill"
    if old == "correct":
        return "kept" if new == "correct" else "lost"
    return "recovered" if new == "correct" else "unresolved"


def evaluate_revision(before: object, after: object, first: object, second: object) -> dict[str, object]:
    previous = _outcomes(before, first)
    current = _outcomes(after, second)
    original = cast(_Case, before)
    revised = _revision(original, cast(_Case, after))
    totals: dict[str, int] = dict.fromkeys((
        "updated", "stale", "missed", "wrong", "kept", "lost", "recovered", "unresolved",
        "withheld", "new_fill", "cleared", "persisting_fill",
    ), 0)
    rows: list[dict[str, str]] = []
    for key, old in previous.items():
        new = current[key]
        if key != revised:
            effect = _stable_effect(old, new)
        elif new == "wrong":
            saved = cast(_Capture, second)
            choice = saved["reply"]["answers"][key]["choice"]
            effect = "stale" if choice == original["fields"][key]["expected"] else "wrong"
        else:
            effect = "updated" if new == "correct" else "missed"
        totals[effect] += 1
        rows.append({"field": key, "before": old, "after": new, "effect": effect})

    passed = all(outcome in ("correct", "withheld") for side in (previous, current) for outcome in side.values())
    return {"schema": "jev-field-revision/v1", "passed": passed, "totals": totals, "rows": rows}

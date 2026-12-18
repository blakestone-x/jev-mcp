"""Strict JSON parsing shared by the local N-best commands."""

from typing import cast


def exact_object(value: object, keys: set[str], label: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"invalid {label} fields")
    fields = cast(dict[str, object], value)
    if set(fields) != keys:
        raise ValueError(f"invalid {label} fields")
    return fields


def reject_duplicate_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result

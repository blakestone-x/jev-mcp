"""Validate half-open speech intervals on the shared call clock."""

from typing import cast


def span(value: object) -> tuple[int, int]:
    if type(value) is not list:
        raise ValueError("expected a two-element span_ms array")
    start, end = cast(list[object], value)
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= 86_400_000:
        raise ValueError("expected increasing integer milliseconds within one day")
    return start, end

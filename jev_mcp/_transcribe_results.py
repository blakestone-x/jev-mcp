"""Read one saved Transcribe Streaming TranscriptEvent, not a batch transcript."""

import json
from decimal import Decimal, DecimalException
from math import isfinite
from pathlib import Path
from typing import cast

from ._nbest_io import exact_object, reject_duplicate_fields
from ._rank_baseline import MAX_BYTES
from ._turn_clock import span
from .choice_capture import read_capture_input


def _number(token: str) -> Decimal:
    if not isfinite(float(token)):
        raise ValueError("expected a finite number")
    return Decimal(token)


def _milliseconds(value: object) -> int:
    if type(value) not in (int, Decimal):
        raise ValueError("expected numeric seconds")
    seconds = Decimal(cast(int | Decimal, value))
    # Compare before scaling: multiplication can round long fractional tails.
    if not 0 <= seconds <= 86400 or seconds != seconds.quantize(Decimal("0.001")):
        raise ValueError("expected exact milliseconds within a day")
    return int(seconds * 1000)


def _records(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list) or not value or not all(isinstance(x, dict) for x in cast(list[object], value)):
        raise ValueError("expected a nonempty array of objects")
    return cast(list[dict[str, object]], value)


def caller_finals(results: Path, channel: str) -> dict[str, tuple[str, int, int]]:
    """Validate both channels before returning only the selected caller's finals."""
    channels = ("ch_0", "ch_1")
    if channel not in channels:
        raise ValueError("invalid caller channel")
    raw = read_capture_input(results, "transcribe results", limit=MAX_BYTES)
    if len(raw) > MAX_BYTES:
        raise ValueError("transcribe results too large")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_fields,
                          parse_float=_number, parse_constant=_number)
        event = exact_object(data, {"Transcript"}, "event")
        transcript = exact_object(event["Transcript"], {"Results"}, "transcript")
        seen: set[str] = set()
        finals: dict[str, tuple[str, int, int]] = {}
        for row in _records(transcript["Results"]):
            key = row.get("ResultId")
            if not isinstance(key, str) or not key.strip() or key in seen:
                raise ValueError("missing or duplicate result ID")
            seen.add(key)
            if row.get("ChannelId") not in channels or row.get("IsPartial") is not False:
                raise ValueError("expected a final result with a channel")
            text = _records(row.get("Alternatives"))[0].get("Transcript")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("missing transcript")
            start, end = span([_milliseconds(row.get("StartTime")), _milliseconds(row.get("EndTime"))])
            if row["ChannelId"] == channel:
                finals[key] = (text, start, end)
        return finals
    except (DecimalException, RecursionError, ValueError):
        raise ValueError("invalid Transcribe event") from None

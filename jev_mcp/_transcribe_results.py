"""Read a single saved TranscriptEvent or an ordered, session-bound event stream."""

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


Finals = dict[str, tuple[str, int, int]]


def _read(results: Path) -> bytes:
    raw = read_capture_input(results, "transcribe results", limit=MAX_BYTES)
    if len(raw) > MAX_BYTES:
        raise ValueError("transcribe results too large")
    return raw


def _parse(raw: bytes) -> object:
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_fields,
                          parse_float=_number, parse_constant=_number)
    except (DecimalException, RecursionError, ValueError):
        raise ValueError("invalid Transcribe event") from None


def _collect(events: list[object], channel: str, *, stream: bool) -> tuple[Finals, dict[str, int]]:
    channels = ("ch_0", "ch_1")
    if channel not in channels:
        raise ValueError("invalid caller channel")
    seen: set[str] = set()
    finals: Finals = {}
    partials = 0
    for data in events:
        event = exact_object(data, {"Transcript"}, "event")
        transcript = exact_object(event["Transcript"], {"Results"}, "transcript")
        for row in _records(transcript["Results"]):
            key = row.get("ResultId")
            if not isinstance(key, str) or not key.strip():
                raise ValueError("missing result ID")
            partial = row.get("IsPartial")
            if row.get("ChannelId") not in channels or type(partial) is not bool or (partial and not stream):
                raise ValueError("invalid channel or partial status")
            text = _records(row.get("Alternatives"))[0].get("Transcript")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("missing transcript")
            start, end = span([_milliseconds(row.get("StartTime")), _milliseconds(row.get("EndTime"))])
            if partial:
                # Even stable words in a partial do not establish a final result ID.
                partials += 1
                continue
            if key in seen:
                raise ValueError("duplicate final result ID")
            seen.add(key)
            if row["ChannelId"] == channel:
                finals[key] = (text, start, end)
    if stream and not finals:
        raise ValueError("missing caller final")
    return finals, {"events": len(events), "partials": partials,
                    "caller_finals": len(finals), "other_finals": len(seen) - len(finals)}


def caller_finals(results: Path, channel: str) -> Finals:
    """Validate both channels before returning only the selected caller's finals."""
    finals, _ = _collect([_parse(_read(results))], channel, stream=False)
    return finals


def stream_finals(
    results: Path, channel: str, call: str, session: str, event_count: int,
) -> tuple[Finals, dict[str, int]]:
    """Require one complete, ordered JSONL snapshot of the declared call session."""
    lines = _read(results).removesuffix(b"\n").split(b"\n")
    if type(event_count) is not int or len(lines) != event_count:
        raise ValueError("unexpected event count")
    events: list[object] = []
    for seq, line in enumerate(lines, 1):
        item = exact_object(_parse(line), {"seq", "session", "call", "event"}, "stream entry")
        if type(item["seq"]) is not int or item["seq"] != seq:
            raise ValueError("unexpected sequence")
        if item["session"] != session or item["call"] != call:
            raise ValueError("unexpected session or call")
        events.append(item["event"])
    return _collect(events, channel, stream=True)

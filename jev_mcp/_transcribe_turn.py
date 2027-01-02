"""Attach saved caller speech intervals to an explicitly linked transfer turn."""

from pathlib import Path
from typing import cast

from ._nbest_io import exact_object
from ._rank_baseline import utterance_id
from ._transcribe_results import caller_finals, stream_finals
from ._turn_clock import span
from .transfer_continuity import project_trace, transfer_identifier, transfer_number


def _rows(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("expected a reply array")
    return cast(list[object], value)


def timed_turn(turn: dict[str, object], links: dict[str, object], results: Path) -> dict[str, object]:
    return _join(turn, links, results, stream=False)[0]


def stream_turn(
    turn: dict[str, object], links: dict[str, object], results: Path,
) -> tuple[dict[str, object], dict[str, int]]:
    return _join(turn, links, results, stream=True)


def _join(
    turn: dict[str, object], links: dict[str, object], results: Path, *, stream: bool,
) -> tuple[dict[str, object], dict[str, int]]:
    """Join by result ID and offset only. Text is a cross-check, never a join key."""
    exact_object(turn, {"schema", "utterance_id", "trace", "prompt", "replies"}, "turn")
    fields = {"schema", "utterance_id", "clock", "caller_channel", "prompt_span_ms", "replies"}
    if stream:
        fields.update(("session", "event_count"))
    exact_object(links, fields, "links")
    schema = "jev-transcribe-links/v2" if stream else "jev-transcribe-links/v1"
    if turn["schema"] != "jev-field-turn/v1" or links["schema"] != schema:
        raise ValueError("unsupported turn or links schema")
    if links["utterance_id"] != utterance_id(turn["utterance_id"], set()) or links["clock"] != "call-ms":
        raise ValueError("mismatched utterance or clock")
    channel = links["caller_channel"]
    if not isinstance(channel, str) or channel not in ("ch_0", "ch_1"):
        raise ValueError("invalid caller channel")
    prompt = exact_object(turn["prompt"], {"id", "call", "leg", "field", "after_offset"}, "prompt")
    prompt_span = span(links["prompt_span_ms"])
    trace = cast(dict[str, object], turn["trace"])
    call = project_trace(trace).call
    events = cast(list[dict[str, object]], trace["events"])

    if stream:
        session = transfer_identifier(links["session"])
        count = links["event_count"]
        if type(count) is not int or count < 1:
            raise ValueError("expected a positive stream event count")
        finals, counts = stream_finals(results, channel, call, session, count)
    else:
        finals = caller_finals(results, channel)
        counts = {}

    spans: dict[int, list[int]] = {}
    for raw in _rows(links["replies"]):
        link = exact_object(raw, {"offset", "result_id"}, "reply link")
        offset = transfer_number(link["offset"])
        result_id = link["result_id"]
        if not isinstance(result_id, str) or result_id not in finals or offset in spans or offset > len(events):
            raise ValueError("unknown or repeated result or offset")
        text, start, end = finals.pop(result_id)
        event = events[offset - 1]
        if stream and event["call"] != call:
            raise ValueError("linked segment is outside the stream call")
        if event["kind"] != "segment" or event["final"] is not True or event["text"] != text:
            raise ValueError("linked result must match a final segment")
        spans[offset] = [start, end]

    replies: list[dict[str, object]] = []
    for item in _rows(turn["replies"]):
        reply = exact_object(item, {"offset", "prompt_id", "choice"}, "reply")
        interval = spans.pop(transfer_number(reply["offset"]), None)
        if interval is None:
            raise ValueError("missing link or repeated reply offset")
        replies.append({**reply, "span_ms": interval})
    if spans or finals:
        raise ValueError("unused link or caller final")
    return {
        **turn, "schema": "jev-field-turn/v2", "clock": "call-ms",
        "prompt": {**prompt, "span_ms": list(prompt_span)}, "replies": replies,
    }, counts

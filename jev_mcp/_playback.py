"""Audit one ordered playback stream for a previously validated transfer suggestion."""

import json
import re
from typing import cast

from ._nbest_io import exact_object

_NAME = re.compile(r"[a-z][a-z0-9-]{0,31}")


def _canonical(value: object) -> str:
    # Object order is incidental, but True, 1 and 1.0 must remain distinct.
    try:
        return json.dumps(value, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        raise ValueError("invalid playback advisory") from None


def audit_playback(advisory: dict[str, object], raw: object) -> dict[str, object]:
    """Count clean mark signals, not proof of hearing or correctness."""
    trace = exact_object(raw, {"schema", "advisory", "events"}, "playback trace")
    if trace["schema"] != "jev-playback-trace/v1" or _canonical(trace["advisory"]) != _canonical(advisory):
        raise ValueError("playback trace does not match the reviewed advisory")
    suggestion = exact_object(advisory.get("advisory"), {"status", "resource"}, "suggestion")
    if suggestion["status"] != "suggested":
        raise ValueError("playback requires a suggestion")
    if not isinstance(trace["events"], list):
        raise ValueError("expected a playback event array")
    events = cast(list[object], trace["events"])
    if len(events) > 64:
        raise ValueError("too many playback events")

    queued: set[str] = set()
    pending: dict[str, int] = {}
    last_clear = completed = ambiguous = stale = superseded_pending = 0
    corrected = False
    for offset, event in enumerate(events, 1):
        if not isinstance(event, dict):
            raise ValueError("expected a playback event")
        data = cast(dict[str, object], event)
        kind = data.get("kind")
        if kind not in ("queue", "mark", "clear", "correction"):
            raise ValueError("unsupported playback event")
        fields = {"offset", "kind"} if kind in ("clear", "correction") else {"offset", "kind", "name"}
        row = exact_object(data, fields, "playback event")
        if type(row["offset"]) is not int or row["offset"] != offset:
            raise ValueError("expected contiguous playback offsets")
        if kind == "clear":
            # A clear can release outstanding marks without playing their audio.
            last_clear = offset
            continue
        if kind == "correction":
            if not corrected:
                superseded_pending = len(pending)
                corrected = True
            continue

        name = row["name"]
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError("invalid playback name")
        if kind == "queue":
            if name in queued:
                raise ValueError("repeated playback queue")
            queued.add(name)
            pending[name] = offset
            if corrected:
                stale += 1
        elif name not in pending:
            raise ValueError("mark requires an outstanding queue")
        elif pending.pop(name) < last_clear:
            ambiguous += 1
        else:
            completed += 1

    return {
        "schema": "jev-playback-audit/v1",
        "queued": len(queued),
        "completed": completed,
        "ambiguous": ambiguous,
        "pending": len(pending),
        "stale_queues": stale,
        "repeat_queues": max(0, len(queued) - 1),
        "superseded_pending": superseded_pending,
        "needs_review": len(queued) != 1 or completed != 1 or stale > 0 or superseded_pending > 0,
    }

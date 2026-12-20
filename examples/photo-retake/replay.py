"""Replay a bounded fictional retake trace; makes no model or network calls."""

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 128 * 1024
MAX_EVENTS = 256
MAX_SLOTS = 8
KEY = re.compile(r"[a-z][a-z0-9-]{0,47}")
INPUT = "jev-photo-retake-events/v1"
RESULT = "jev-photo-retake-result/v1"
VERDICTS = {
    "usable": ("ready", "usable"),
    "retake": ("retake", "retake_requested"),
    "inaccessible_text": ("review", "inaccessible_text"),
}
STATUSES = ("missing", "pending", "retake", "review", "ready")
FIELDS = {"type", "slot", "attempt", "rubric", "asset"}


class ReplayError(ValueError):
    """Rejected evidence, with a message safe for CLI output."""


def require(condition, message):
    if not condition:
        raise ReplayError(message)


def key(value):
    return isinstance(value, str) and KEY.fullmatch(value) is not None


def unique(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, "duplicate JSON member")
        result[name] = value
    return result


def non_json(_):
    raise ReplayError("unsupported JSON constant")


@dataclass
class Attempt:
    slot: str
    rubric: str
    asset: str
    verdict: str | None = None
    timed_out: bool = False


def attempt_status(attempt):
    if attempt is None:
        return "missing", "no_capture"
    if attempt.verdict is None:
        return "pending", "timeout" if attempt.timed_out else "awaiting_reply"
    return VERDICTS[attempt.verdict]


def replay(document, *, observe=None):
    require(isinstance(document, dict) and set(document) ==
            {"schema", "source", "rubric", "slots", "events"}, "invalid fixture fields")
    require(document["schema"] == INPUT and document["source"] == "fictional",
            "expected an explicitly fictional retake fixture")
    rubric, slots, events = document["rubric"], document["slots"], document["events"]
    require(key(rubric), "invalid rubric identifier")
    require(isinstance(slots, list) and 0 < len(slots) <= MAX_SLOTS
            and all(key(s) for s in slots) and len(set(slots)) == len(slots),
            "invalid required slots")
    require(isinstance(events, list) and len(events) <= MAX_EVENTS, "invalid event count")
    attempts = {}
    current = dict.fromkeys(slots)
    reply_keys = {}
    trace = []

    for index, event in enumerate(events, 1):
        try:
            disposition = apply(event, rubric, attempts, current, reply_keys)
        except ReplayError as exc:
            raise ReplayError(f"event {index}: {exc}") from None
        trace.append({"index": index, "event": event["type"], "slot": event["slot"],
                      "attempt": event["attempt"], "disposition": disposition,
                      "recorded_verdict": event.get("verdict")})
        if observe is not None:
            ready_slots = frozenset(slot for slot, attempt_id in current.items()
                                    if attempt_status(attempts.get(attempt_id))[0] == "ready")
            observe(index, event, disposition, ready_slots)

    rows = []
    for slot, attempt_id in current.items():
        attempt = attempts.get(attempt_id)
        status, reason = attempt_status(attempt)
        rows.append({"slot": slot, "attempt": attempt_id,
                     "asset": attempt.asset if attempt else None,
                     "status": status, "reason": reason})
    counts = Counter(row["status"] for row in rows)
    return {
        "schema": RESULT, "source": "fictional", "rubric": rubric,
        "ready": all(row["status"] == "ready" for row in rows),
        "slots": rows, "counts": {status: counts[status] for status in STATUSES},
        "trace": trace,
    }


def apply(event, rubric, attempts, current, replies):
    require(isinstance(event, dict), "expected an event object")
    kind = event.get("type")
    require(kind in ("capture", "reply", "timeout"), "unsupported event type")
    require(set(event) == (FIELDS | {"reply", "verdict"} if kind == "reply" else FIELDS),
            "invalid event fields")
    for name in ("slot", "attempt", "rubric", "asset"):
        require(key(event[name]), f"invalid {name} identifier")
    slot, attempt_id, asset = event["slot"], event["attempt"], event["asset"]
    require(slot in current, "unknown slot")
    require(event["rubric"] == rubric, "rubric mismatch")

    if kind == "capture":
        require(attempt_id not in attempts, "attempt identifier reused")
        changed = current[slot] is not None
        attempts[attempt_id] = Attempt(slot, rubric, asset)
        current[slot] = attempt_id
        return "superseded_previous" if changed else "queued"

    attempt = attempts.get(attempt_id)
    require(attempt is not None, "unknown attempt")
    require((attempt.slot, attempt.rubric, attempt.asset) == (slot, rubric, asset),
            "attempt binding mismatch")
    stale = current[slot] != attempt_id
    if kind == "timeout":
        if stale:
            return "stale"
        if attempt.verdict is not None:
            return "ignored_after_reply"
        if attempt.timed_out:
            return "duplicate"
        attempt.timed_out = True
        return "pending_timeout"

    reply, verdict = event["reply"], event["verdict"]
    require(key(reply), "invalid reply identifier")
    require(isinstance(verdict, str) and verdict in VERDICTS, "unsupported verdict")
    evidence = (slot, attempt_id, rubric, asset, verdict)
    if reply in replies:
        require(replies[reply] == evidence, "conflicting reuse of reply identifier")
        return "duplicate"
    replies[reply] = evidence
    if stale:
        return "stale"
    if attempt.verdict is not None:
        require(attempt.verdict == verdict, "conflicting verdict for current attempt")
        return "redundant"
    attempt.verdict = verdict
    return "applied"


def read_fixture(path):
    require(path.is_file(), "expected a local JSON fixture")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    require(len(data) <= MAX_BYTES, "fixture exceeds byte limit")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=non_json)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="local fictional JSON event fixture")
    args = parser.parse_args()
    try:
        result = replay(read_fixture(args.fixture))
    except ReplayError as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError):
        print("INVALID: unreadable or malformed fixture", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

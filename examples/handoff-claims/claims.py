"""Audit an ordered, single-release handoff without treating prose as proof."""

import re

_SLUG = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")
_FIELDS = {"id", "kind", "scope", "percent"}
_KINDS = ("suggest", "approve", "receipt", "summary", "dispute")


def _validate(event: dict, index: int, seen: dict[str, str], current_id: str | None) -> None:
    if not isinstance(event, dict) or not _FIELDS <= event.keys():
        raise ValueError(f"event {index}: expected id, kind, scope, percent")
    if event["kind"] == "receipt":
        approval = event.get("approval")
        if not isinstance(approval, str) or seen.get(approval) != "approve":
            raise ValueError(f"event {index}: receipt must name an earlier approval")
        if event.keys() != _FIELDS | {"approval"}:
            raise ValueError(f"event {index}: unexpected receipt fields")
    elif event.keys() not in (_FIELDS, _FIELDS | {"replaces"}):
        raise ValueError(f"event {index}: unexpected fields")
    event_id = event["id"]
    if not isinstance(event_id, str) or not _SLUG.fullmatch(event_id):
        raise ValueError(f"event {index}: expected an ASCII slug for id")
    if event_id in seen:
        raise ValueError(f"event {index}: duplicate id")
    if event["kind"] not in _KINDS:
        raise ValueError(f"event {index}: unknown kind")
    if event["scope"] not in ("staging", "production"):
        raise ValueError(f"event {index}: expected staging or production scope")
    if type(event["percent"]) is not int or not 1 <= event["percent"] <= 100:
        raise ValueError(f"event {index}: percent must be an integer from 1 to 100")
    if event["kind"] == "approve" and current_id is not None:
        if event.get("replaces") != current_id:
            raise ValueError(f"event {index}: replaces must name the current approval")
    elif "replaces" in event:
        raise ValueError(f"event {index}: replaces requires a new and an existing approval")


def audit(events: list[dict], *, trace: list[dict] | None = None) -> list[dict]:
    """Return one row per exact (scope, percent), in first-seen order.

    Evidence is a trace, not a vote: it includes all events for that claim
    and any approval that displaced it. A dispute cannot be cleared here.
    If requested, append one step per event only after the entire audit succeeds.
    """
    if not isinstance(events, list):
        raise ValueError("expected a list of events")
    if trace is not None and (not isinstance(trace, list) or trace is events):
        raise ValueError("expected a separate trace list")

    steps = []
    seen: dict[str, str] = {}
    rows: dict[tuple[str, int], dict] = {}
    current_id = None
    current = None
    for index, event in enumerate(events, 1):
        _validate(event, index, seen, current_id)
        event_id = event["id"]
        seen[event_id] = event["kind"]
        key = event["scope"], event["percent"]
        row = rows.get(key)
        before = row["status"] if row else None
        if row is None:
            row = rows[key] = {"scope": key[0], "percent": key[1], "status": "unsupported", "evidence": []}
        row["evidence"].append(event_id)

        if event["kind"] == "approve":
            if current is None:
                reason = "First approval. A matching receipt is still needed."
            elif current is row:
                reason = "Same scope and percentage, new approval. It needs its own receipt."
            else:
                reason = "This approval supersedes the previous one and needs its own receipt."
                current["evidence"].append(event_id)
                if current["status"] != "disputed":
                    current["status"] = "superseded"
            current_id, current = event_id, row
            if before == "disputed":
                reason += " The dispute remains open."
            else:
                row["status"] = "approved"
        elif event["kind"] == "receipt":
            if event["approval"] != current_id:
                reason = (
                    "The receipt names a superseded approval. Only a receipt naming the current approval can count."
                )
            elif current["scope"] != row["scope"]:
                reason = "The receipt covers a different scope from the current approval."
            elif current["percent"] != row["percent"]:
                reason = "The receipt covers a different percentage from the current approval."
            elif before == "disputed":
                reason = "The receipt matches, but it cannot clear the dispute."
            elif before == "confirmed":
                reason = "A previous receipt already confirmed this approval."
            else:
                reason = "The receipt matches the current approval, scope and percentage."
                row["status"] = "confirmed"
        elif event["kind"] == "dispute":
            reason = "The dispute takes precedence over approvals and receipts."
            row["status"] = "disputed"
        elif event["kind"] == "summary":
            reason = "Repeating a claim in a summary adds no proof."
        else:
            reason = "A suggestion neither approves nor confirms a rollout."

        if trace is not None:
            steps.append(
                {
                    "event": event.copy(),
                    "before": before,
                    "after": row["status"],
                    "current": current_id,
                    "reason": reason,
                }
            )

    if trace is not None:
        trace.extend(steps)
    return list(rows.values())

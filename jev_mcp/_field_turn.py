"""Bind one disputed field to annotated final segments after a transfer."""

from typing import TypedDict, cast

from ._field_reask import reask, reask_bounds
from ._nbest_io import exact_object
from .transfer_continuity import project_trace, transfer_identifier, transfer_number


class _Field(TypedDict):
    options: dict[str, str]


class _Review(TypedDict):
    fields: dict[str, _Field]


def turn_report(
    key: str, case: object, texts: list[str], captures: dict[str, object], raw: object,
) -> dict[str, object]:
    report, _ = turn_review(key, case, texts, captures, raw)
    return report


def turn_review(
    key: str, case: object, texts: list[str], captures: dict[str, object], raw: object,
) -> tuple[dict[str, object], dict[int, str]]:
    """Keep per-annotation reasons separate from the public counts-only report."""
    data = exact_object(raw, {"schema", "utterance_id", "trace", "prompt", "replies"}, "field turn")
    if data["schema"] != "jev-field-turn/v1" or data["utterance_id"] != key:
        raise ValueError("invalid or mismatched field turn")
    plan = reask(key, case, texts, captures)
    prompt = exact_object(data["prompt"], {"id", "call", "leg", "field", "after_offset"}, "prompt")
    prompt_id = transfer_identifier(prompt["id"])
    field = prompt["field"]
    if not isinstance(field, str) or field not in cast(list[str], plan["fields"]):
        raise ValueError("expected a disputed field")
    fields = cast(_Review, case)["fields"]
    options = fields[field]["options"]

    trace = cast(dict[str, object], data["trace"])
    projection = project_trace(trace)
    leg = projection.active_leg
    cutoff = transfer_number(prompt["after_offset"])
    if (not projection.transfers or leg is None or prompt["leg"] != leg or prompt["call"] != projection.call
            or not projection.transfers[-1].offset <= cutoff <= projection.through_offset):
        raise ValueError("prompt must follow the latest transfer on the active leg")

    # Validate even ignored annotations against the ledger. Only the projector
    # determines which offsets are canonical finals, never a duplicate delivery.
    events = cast(list[dict[str, object]], trace["events"])
    finals = {s.offset for s in projection.finals[leg]}
    if not isinstance(data["replies"], list):
        raise ValueError("expected a reply list")
    replies = cast(list[object], data["replies"])
    reasons: dict[int, str] = {}
    choices: set[str] = set()
    eligible = 0
    for item in replies:
        reply = exact_object(item, {"offset", "prompt_id", "choice"}, "reply")
        offset = transfer_number(reply["offset"])
        if offset in reasons or offset > len(events) or events[offset - 1]["kind"] != "segment":
            raise ValueError("expected a distinct segment offset")
        choice = reply["choice"]
        if not isinstance(choice, str) or (choice != "abstain" and choice not in options):
            raise ValueError("invalid field choice")
        linked = transfer_identifier(reply["prompt_id"])
        event = events[offset - 1]
        if event["call"] == projection.call and event["leg"] != leg:
            reasons[offset] = "previous_leg"
        elif offset not in finals:
            reasons[offset] = "noncanonical"
        elif offset <= cutoff:
            reasons[offset] = "cutoff"
        elif linked != prompt_id:
            reasons[offset] = "other_prompt"
        else:
            reasons[offset] = "eligible"
            eligible += 1
            choices.add(choice)

    status = "missing" if not choices else "accepted" if len(choices) == 1 else "conflict"
    answers: dict[str, str | None] = dict.fromkeys(fields)
    if status == "accepted":
        answers[field] = next(iter(choices))
    partial = {"schema": "jev-field-partial/v1", "utterance_id": key, "answers": answers}
    return {
        "schema": "jev-field-turn-report/v1", "status": status,
        "eligible": eligible, "ignored": len(replies) - eligible,
        "bounds": reask_bounds(key, case, texts, captures, partial),
    }, reasons

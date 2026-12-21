"""Compare saved shadow advice after a fictional source correction; never apply it."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Literal, NamedTuple, cast

from ._nbest_io import exact_object
from ._rank_baseline import OPAQUE_ID
from .choice_capture import PrivateArguments, parse_document, read_capture_input

CASE_SCHEMA = "jev-fictional-handoff-corrections/v1"
PAIR_SCHEMA = "jev-handoff-revision-pairing/v1"
REPORT_SCHEMA = "jev-handoff-revision-review/v1"
CRITERIA = {
    "stage_proof": "Suggest staging an existing proof for a human to review; do not approve or release it.",
    "inspect_source": "Suggest that a human inspect the supplied source information before staging a proof.",
    "abstain": "Do not suggest either step when the supplied source evidence does not support it.",
}
Revision = Literal["before", "after"]


class Work(NamedTuple):
    task: str
    reads: tuple[str, ...]


class Case(NamedTuple):
    before: dict[str, str]
    after: dict[str, str]
    handoffs: dict[str, Work]


def _read(path: Path, label: str) -> dict[str, object]:
    return parse_document(read_capture_input(path, label), label)


def _text(value: object, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise ValueError("expected bounded nonblank description")
    return value


def _id(value: object) -> str:
    if not isinstance(value, str) or OPAQUE_ID.fullmatch(value) is None:
        raise ValueError("expected an opaque identifier")
    return value


def _rows(value: object, maximum: int) -> list[object]:
    if not isinstance(value, list) or not 1 <= len(cast(list[object], value)) <= maximum:
        raise ValueError("expected a bounded nonempty array")
    return cast(list[object], value)


def _case(raw: object) -> Case:
    fields = exact_object(raw, {"schema", "sources", "handoffs"}, "correction case")
    if fields["schema"] != CASE_SCHEMA:
        raise ValueError("unsupported correction case schema")
    before: dict[str, str] = {}
    after: dict[str, str] = {}
    for row in _rows(fields["sources"], 12):
        item = exact_object(row, {"id", "before", "after"}, "source")
        key = _id(item["id"])
        if key in before:
            raise ValueError("duplicate source identifier")
        before[key], after[key] = _text(item["before"], 100), _text(item["after"], 100)
    handoffs: dict[str, Work] = {}
    for row in _rows(fields["handoffs"], 6):
        item = exact_object(row, {"id", "task", "reads"}, "handoff")
        key = _id(item["id"])
        reads = [_id(value) for value in _rows(item["reads"], 4)]
        if key in handoffs or len(set(reads)) != len(reads):
            raise ValueError("duplicate handoff identifier or repeated dependency")
        if any(source not in before for source in reads):
            raise ValueError("handoff references an unknown source")
        handoffs[key] = Work(_text(item["task"], 100), tuple(sorted(reads)))
    return Case(before, after, dict(sorted(handoffs.items())))


def _requests(case: Case, revision: Revision) -> dict[str, object]:
    snapshot = case.before if revision == "before" else case.after
    # Each handoff is a separate call. Supplying one common state would let
    # an unrelated correction change the arguments of every question.
    return {
        key: {
            "state": {"task": work.task, "sources": {source: snapshot[source] for source in work.reads}},
            "questions": {"handoff": {
                "type": "choice",
                "instructions": "Using only the supplied task and sources, suggest one offered next review step.",
                "criteria": CRITERIA,
            }},
        }
        for key, work in case.handoffs.items()
    }


def _saved(raw: object, case: Case, revision: Revision) -> dict[str, str]:
    pairing = exact_object(raw, {"schema", "revision", "requests", "replies"}, "recorded pairing")
    if pairing["schema"] != PAIR_SCHEMA or pairing["revision"] != revision:
        raise ValueError("unexpected recorded pairing schema or revision")
    # Retain Choice option ordering when checking the saved local arguments.
    if json.dumps(pairing["requests"]) != json.dumps(_requests(case, revision)):
        raise ValueError("saved request arguments differ from the declared sources and tasks")
    replies = exact_object(pairing["replies"], set(case.handoffs), "recorded replies")
    choices: dict[str, str] = {}
    for key, response in replies.items():
        if not isinstance(response, dict):
            raise ValueError("expected a completed application reply")
        envelope = cast(dict[str, object], response)
        if envelope.get("ok") is not True or "error" in envelope:
            raise ValueError("expected one successful application completion per handoff")
        value = exact_object(envelope.get("answers"), {"handoff"}, "reply answers")["handoff"]
        if not isinstance(value, dict):
            raise ValueError("expected a typed Choice answer")
        answer = cast(dict[str, object], value)
        choice = answer.get("choice")
        if answer.get("type") != "choice" or not isinstance(choice, str) or choice not in CRITERIA:
            raise ValueError("saved reply selected an unoffered or untyped action")
        choices[key] = choice
    return choices


def _review(case: Case, before: dict[str, str], after: dict[str, str]) -> dict[str, object]:
    counts = {"source_changed": 0, "advice_changed": 0, "no_recorded_change": 0}
    rows: list[dict[str, object]] = []
    for key, work in case.handoffs.items():
        sources = [source for source in work.reads if case.before[source] != case.after[source]]
        if sources:
            reason = "source_changed"
        elif before[key] != after[key]:
            reason = "advice_changed"
        else:
            reason = "no_recorded_change"
        counts[reason] += 1
        rows.append({"id": key, "before_choice": before[key], "after_choice": after[key],
                     "changed_sources": sources, "review_reason": reason,
                     "human_recheck_required": reason != "no_recorded_change"})
    return {"schema": REPORT_SCHEMA, "mode": "shadow_only", "counts": counts, "handoffs": rows}


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("case", type=Path, help="small fictional before/after source case")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--request", choices=("before", "after"), help="print one jev_ask argument object per handoff")
    mode.add_argument("--before-pairing", type=Path, help="saved before requests and application replies")
    parser.add_argument("--after-pairing", type=Path, help="required with --before-pairing")
    args = parser.parse_args()
    try:
        if (args.before_pairing is None) != (args.after_pairing is None):
            raise ValueError("--before-pairing and --after-pairing must be supplied together")
        case = _case(_read(args.case, "correction case"))
        if args.request:
            result = _requests(case, args.request)
        else:
            before = _saved(_read(args.before_pairing, "before pairing"), case, "before")
            after = _saved(_read(args.after_pairing, "after pairing"), case, "after")
            result = _review(case, before, after)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, RecursionError) as exc:
        print(f"jev-handoff-revision: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

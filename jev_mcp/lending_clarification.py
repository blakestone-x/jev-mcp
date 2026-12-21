"""Plan one known-answer clarification over explicitly eligible fictional lending options."""

from __future__ import annotations

import json
import sys
from hashlib import sha256
from pathlib import Path
from typing import Literal, NamedTuple, TypedDict, cast

from ._nbest_io import exact_object
from ._rank_baseline import OPAQUE_ID
from .choice_capture import PrivateArguments, parse_document, read_capture_input

CASE_SCHEMA = "jev-fictional-lending-clarification/v1"
REQUEST_SCHEMA = "jev-lending-clarification-request/v1"
CHOICE_SCHEMA = "jev-lending-clarification-choice/v1"
SCHEMA = "jev-lending-clarification/v1"


class World(NamedTuple):
    id: str
    option: str
    answers: dict[str, bool]


class Case(NamedTuple):
    options: dict[str, bool]
    questions: dict[str, str]
    worlds: list[World]


class Profile(TypedDict):
    id: str
    yes_options: int
    no_options: int
    worst_known_answer: int
    reduces_both: bool
    resolves_both: bool


class Plan(NamedTuple):
    eligible: list[str]
    branches: dict[str, tuple[set[str], set[str]]]
    profiles: list[Profile]
    optimal: list[str]
    no_question_reason: str | None


def read(path: Path, label: str) -> dict[str, object]:
    return parse_document(read_capture_input(path, label), label)


def ident(value: object) -> str:
    if not isinstance(value, str) or OPAQUE_ID.fullmatch(value) is None:
        raise ValueError("expected an opaque identifier")
    return value


def rows(value: object, minimum: int, maximum: int) -> list[object]:
    if not isinstance(value, list) or not minimum <= len(cast(list[object], value)) <= maximum:
        raise ValueError("invalid explicit array size")
    return cast(list[object], value)


def parse_case(raw: object) -> Case:
    item = exact_object(raw, {"schema", "options", "questions", "worlds"}, "lending scenario")
    if item["schema"] != CASE_SCHEMA:
        raise ValueError("unsupported lending scenario schema")

    options: dict[str, bool] = {}
    for row in rows(item["options"], 1, 12):
        data = exact_object(row, {"id", "eligible"}, "option")
        key, allowed = ident(data["id"]), data["eligible"]
        if key in options or type(allowed) is not bool:
            raise ValueError("duplicate option or non-Boolean eligibility")
        options[key] = allowed

    questions: dict[str, str] = {}
    for row in rows(item["questions"], 0, 12):
        data = exact_object(row, {"id", "text"}, "question")
        key, text = ident(data["id"]), data["text"]
        if key == "abstain" or key in questions or not isinstance(text, str) or not text.strip() or len(text) > 120:
            raise ValueError("duplicate, reserved or invalid question")
        questions[key] = text

    seen: set[str] = set()
    worlds: list[World] = []
    for row in rows(item["worlds"], 1, 48):
        data = exact_object(row, {"id", "option", "answers"}, "possible world")
        key, option = ident(data["id"]), ident(data["option"])
        if key in seen or option not in options:
            raise ValueError("duplicate world or unknown option")
        seen.add(key)
        values = exact_object(data["answers"], set(questions), "possible world answers")
        if any(type(value) is not bool for value in values.values()):
            raise ValueError("world answers must be exact Booleans")
        worlds.append(World(key, option, cast(dict[str, bool], values)))
    if {world.option for world in worlds} != options.keys():
        raise ValueError("each listed option requires at least one explicit world")
    return Case(options, questions, worlds)


def case_fingerprint(case: Case) -> str:
    # This is local change detection, not a signature or provider identity.
    data = [CASE_SCHEMA, case.options, case.questions, sorted(case.worlds, key=lambda row: row.id)]
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")
    return sha256(canonical).hexdigest()


def plan(case: Case) -> Plan:
    eligible = sorted(key for key, allowed in case.options.items() if allowed)
    live = [world for world in case.worlds if case.options[world.option]]
    candidates: dict[str, tuple[set[str], set[str]]] = {}
    profiles: list[Profile] = []
    for key in sorted(case.questions):
        yes = {world.option for world in live if world.answers[key]}
        no = {world.option for world in live if not world.answers[key]}
        worst = max(len(yes), len(no))
        candidates[key] = (yes, no)
        useful = bool(yes and no and worst < len(eligible))
        profiles.append({"id": key, "yes_options": len(yes), "no_options": len(no),
                         "worst_known_answer": worst, "reduces_both": useful,
                         "resolves_both": useful and worst == 1})
    useful_profiles = [row for row in profiles if row["reduces_both"]]
    best = min((row["worst_known_answer"] for row in useful_profiles), default=None)
    optimal = [row["id"] for row in useful_profiles if row["worst_known_answer"] == best]
    reason = ("no_eligible_option" if not eligible else "already_one_eligible_option" if len(eligible) == 1 else
              None if optimal else "no_discriminating_question")
    return Plan(eligible, candidates, profiles, optimal, reason)


def arguments(case: Case, planned: Plan) -> dict[str, object] | None:
    if not planned.optimal:
        return None
    return {
        "state": {"task": "Choose one clear question the borrower can answer at the fictional lending desk.",
                  "known_answer_worst_case": min(row["worst_known_answer"] for row in planned.profiles
                                                 if row["id"] in planned.optimal)},
        "questions": {"clarifier": {"type": "choice",
                                    "instructions": "Select an offered question or abstain. Never approve a loan.",
                                    "criteria": {**{key: case.questions[key] for key in planned.optimal},
                                                 "abstain": "Do not suggest a question."}}},
    }


def recorded_choice(raw: object, expected: dict[str, object], planned: Plan, fingerprint: str) -> str | None:
    paired = exact_object(raw, {"schema", "case_sha256", "arguments", "reply"}, "saved Choice pairing")
    if paired["case_sha256"] != fingerprint:
        raise ValueError("saved Choice pairing differs from the current local case")
    if paired["schema"] != CHOICE_SCHEMA or json.dumps(paired["arguments"]) != json.dumps(expected):
        raise ValueError("saved Choice pairing differs from offered arguments")
    response = paired["reply"]
    if not isinstance(response, dict):
        raise ValueError("expected a completed saved application reply")
    envelope = cast(dict[str, object], response)
    if envelope.get("ok") is not True or "error" in envelope:
        raise ValueError("expected a successful saved application reply")
    answers = exact_object(envelope.get("answers"), {"clarifier"}, "saved answers")
    raw_choice = answers["clarifier"]
    if not isinstance(raw_choice, dict):
        raise ValueError("expected a typed saved Choice")
    answer = cast(dict[str, object], raw_choice)
    picked = answer.get("choice")
    if answer.get("type") != "choice" or not isinstance(picked, str) or picked not in {*planned.optimal, "abstain"}:
        raise ValueError("saved Choice selected an unoffered question")
    return None if picked == "abstain" else picked


def receipt(
    case: Case, planned: Plan, picked: str | None, source: str, fingerprint: str, *, asked: str | None = None,
    answer: Literal["yes", "no", "unknown"] | None = None,
) -> dict[str, object]:
    remaining = planned.eligible
    if answer is not None:
        if picked is None or picked != asked:
            raise ValueError("recorded answer must name the selected question")
        if answer != "unknown":
            remaining = sorted(planned.branches[picked][0 if answer == "yes" else 1])
            if not remaining:
                raise ValueError("answer falls outside the modeled possibilities")
    status = ("unknown_answer_retained_all" if answer == "unknown" else
              "one_remaining" if answer is not None and len(remaining) == 1 else
              "still_ambiguous" if answer is not None else
              "question_suggested" if picked is not None else planned.no_question_reason or "recorded_choice_abstained")
    return {
        "schema": SCHEMA, "mode": "shadow_only", "status": status, "case_sha256": fingerprint,
        "eligible_options": planned.eligible,
        "excluded_by_declared_eligibility": sorted(key for key, allowed in case.options.items() if not allowed),
        "questions": planned.profiles, "equally_best_question_ids": planned.optimal,
        "suggestion": None if picked is None else {"id": picked, "text": case.questions[picked]},
        "suggestion_basis": source, "recorded_answer": answer,
        "remaining_options": remaining,
    }


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("case", type=Path, help="bounded local fictional scenario")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--request", action="store_true", help="emit optional offline jev_ask arguments only")
    modes.add_argument("--choice", type=Path, help="local frozen arguments and recorded Choice reply")
    parser.add_argument("--asked", help="selected question ID for a recorded human answer")
    parser.add_argument("--answer", choices=("yes", "no", "unknown"), help="one recorded human answer")
    parser.add_argument("--case-sha256", help="fingerprint from the plan when recording a manual answer")
    args = parser.parse_args()
    try:
        if (args.asked is None) != (args.answer is None) or (args.request and args.answer is not None):
            raise ValueError("recording an answer requires --asked and --answer in review mode")
        case = parse_case(read(args.case, "lending case"))
        fingerprint = case_fingerprint(case)
        if args.case_sha256 is not None and (args.answer is None or args.case_sha256 != fingerprint):
            raise ValueError("recorded answer fingerprint differs from the current local case")
        if args.answer is not None and args.choice is None and args.case_sha256 is None:
            raise ValueError("recording a manual answer requires the earlier plan's --case-sha256")
        planned = plan(case)
        offered = arguments(case, planned)
        if args.request:
            result = {"schema": REQUEST_SCHEMA, "reason": planned.no_question_reason,
                      "case_sha256": fingerprint, "arguments": offered}
        else:
            if args.choice is not None:
                if offered is None:
                    raise ValueError("no clarifying question was offered for this case")
                picked = recorded_choice(read(args.choice, "saved Choice"), offered, planned, fingerprint)
                basis = "recorded_choice"
            else:
                picked = planned.optimal[0] if planned.optimal else None
                basis = "minimax_then_lexical_id"
            result = receipt(case, planned, picked, basis, fingerprint, asked=args.asked, answer=args.answer)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, RecursionError) as exc:
        print(f"jev-lending-clarification: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

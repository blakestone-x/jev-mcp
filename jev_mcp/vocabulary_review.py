"""Offline rehearsal of advisory SKOS links against a bounded local graph projection."""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict, cast

from ._local_output import write_new_private
from ._nbest_io import exact_object, reject_duplicate_fields
from ._rank_baseline import OPAQUE_ID

SCHEMA = "jev-fictional-vocabulary-case/v1"
SNAPSHOT_SCHEMA = "jev-vocabulary-request-snapshot/v1"
PACKET_SCHEMA = "jev-vocabulary-local-pairing/v1"
MAX_BYTES = 65_536
MAX_ARTIFACT_BYTES = 512 * 1024
CHOICES = {
    "exact": "Left and right can be used interchangeably across a wide range of retrieval tasks.",
    "close": "Left and right can be used interchangeably only in some retrieval tasks.",
    "broad": "The concept on the right is broader than the concept on the left.",
    "narrow": "The concept on the right is narrower than the concept on the left.",
    "related": "The concepts are associated but are not interchangeable or broader/narrower.",
    "abstain": "There is not enough evidence to recommend one of the offered relationships.",
}
CLASHING = {"broad", "narrow", "related"}


@dataclass(frozen=True)
class Concept:
    scheme: str
    description: str


@dataclass(frozen=True, order=True)
class Pair:
    id: str
    left: str
    right: str


@dataclass(frozen=True, order=True)
class Link:
    pair: Pair
    relation: str


class Conflict(TypedDict):
    mapping_id: str
    relation: str
    left: str
    right: str
    exact_chain: list[str]


@dataclass(frozen=True)
class Case:
    concepts: dict[str, Concept]
    baseline: tuple[Link, ...]
    proposals: tuple[Pair, ...]


def _constant(_value: str) -> object:
    raise ValueError("nonfinite JSON constant")


def _read(path: Path, label: str, limit: int = MAX_BYTES) -> object:
    try:
        if not path.is_file():
            raise ValueError
        with path.open("rb") as stream:
            content = stream.read(limit + 1)
        if len(content) > limit:
            raise ValueError
        return json.loads(content.decode("utf-8"), object_pairs_hook=reject_duplicate_fields,
                          parse_constant=_constant)
    except (OSError, ValueError, RecursionError):
        raise ValueError(f"expected a bounded UTF-8 {label} JSON object with unique fields") from None


def _id(value: object) -> str:
    if not isinstance(value, str) or OPAQUE_ID.fullmatch(value) is None:
        raise ValueError("expected an opaque identifier")
    return value


def _records(value: object, low: int, high: int) -> list[object]:
    if not isinstance(value, list) or not low <= len(cast(list[object], value)) <= high:
        raise ValueError("record count is out of bounds")
    return cast(list[object], value)


def _load_case(value: object) -> Case:
    data = exact_object(value, {"schema", "concepts", "baseline", "proposals"}, "case")
    if data["schema"] != SCHEMA:
        raise ValueError("unsupported vocabulary case schema")
    concepts: dict[str, Concept] = {}
    for record in _records(data["concepts"], 2, 64):
        row = exact_object(record, {"id", "scheme", "description"}, "concept")
        ident, scheme, desc = _id(row["id"]), _id(row["scheme"]), row["description"]
        if ident in concepts or not isinstance(desc, str) or not desc.strip() or len(desc) > 240:
            raise ValueError("duplicate concept or invalid concept description")
        concepts[ident] = Concept(scheme, desc)

    seen: set[str] = set()

    def pair(row: dict[str, object]) -> Pair:
        ident, left, right = _id(row["id"]), _id(row["left"]), _id(row["right"])
        if ident in seen:
            raise ValueError("duplicate link identifier")
        if left not in concepts or right not in concepts or concepts[left].scheme == concepts[right].scheme:
            raise ValueError("both endpoints must name known concepts in distinct schemes")
        seen.add(ident)
        return Pair(ident, left, right)

    baseline: list[Link] = []
    edges: set[tuple[str, str, str]] = set()
    for record in _records(data["baseline"], 0, 128):
        row = exact_object(record, {"id", "left", "right", "relation"}, "baseline link")
        rel = row["relation"]
        if not isinstance(rel, str) or rel not in CHOICES or rel == "abstain":
            raise ValueError("unsupported baseline mapping relation")
        entry = pair(row)
        if rel == "narrow":
            key = entry.right, entry.left, "broad"
        elif rel == "broad":
            key = entry.left, entry.right, rel
        else:
            key = min(entry.left, entry.right), max(entry.left, entry.right), rel
        if key in edges:
            raise ValueError("duplicate asserted mapping")
        edges.add(key)
        baseline.append(Link(entry, rel))

    proposals: list[Pair] = []
    distinct_pairs: set[frozenset[str]] = set()
    for record in _records(data["proposals"], 1, 24):
        entry = pair(exact_object(record, {"id", "left", "right"}, "proposal"))
        endpoints = frozenset((entry.left, entry.right))
        if endpoints in distinct_pairs:
            raise ValueError("duplicate candidate pair")
        distinct_pairs.add(endpoints)
        proposals.append(entry)
    return Case(concepts, tuple(sorted(baseline)), tuple(sorted(proposals)))


def _request(case: Case) -> dict[str, object]:
    referenced = {ident for pair in case.proposals for ident in (pair.left, pair.right)}
    return {
        "state": {"concepts": {ident: {
            "scheme": case.concepts[ident].scheme, "description": case.concepts[ident].description,
        } for ident in sorted(referenced)}},
        "questions": {pair.id: {
            "type": "choice",
            "instructions": f"Using the supplied descriptions, compare left {pair.left} to right {pair.right}. "
                            "Recommend one offered relation or abstain. This is not an approval.",
            "criteria": CHOICES,
        } for pair in case.proposals},
    }


def _snapshot(case: Case) -> dict[str, object]:
    def pair_fields(pair: Pair) -> dict[str, str]:
        return {"id": pair.id, "left": pair.left, "right": pair.right}

    return {
        "schema": SNAPSHOT_SCHEMA,
        "case": {
            "schema": SCHEMA,
            "concepts": [{"id": ident, "scheme": row.scheme, "description": row.description}
                         for ident, row in sorted(case.concepts.items())],
            "baseline": [{**pair_fields(link.pair), "relation": link.relation} for link in case.baseline],
            "proposals": [pair_fields(pair) for pair in case.proposals],
        },
        "request": _request(case),
    }


def _check_snapshot(case: Case, value: object) -> dict[str, object]:
    fields = exact_object(value, {"schema", "case", "request"}, "request snapshot")
    if fields["schema"] != SNAPSHOT_SCHEMA:
        raise ValueError("unsupported vocabulary request snapshot schema")
    try:
        frozen = _load_case(fields["case"])
    except ValueError:
        raise ValueError("invalid frozen vocabulary case") from None
    if frozen != case:
        raise ValueError("current vocabulary case differs from the frozen case")
    # Concept/request ordering is canonical. In the request, preserve member
    # order as well: reordering the offered Choice criteria is not a replay.
    if json.dumps(fields["request"]) != json.dumps(_request(case)):
        raise ValueError("saved request differs from the generated jev_ask arguments")
    return _snapshot(case)


def _read_recorded_choices(case: Case, value: object) -> dict[str, str]:
    fields = exact_object(value, {pair.id for pair in case.proposals}, "recorded choice")
    choices: dict[str, str] = {}
    for pair in case.proposals:
        selection = fields[pair.id]
        if not isinstance(selection, str) or selection not in CHOICES:
            raise ValueError("recorded choice selected an unoffered relationship")
        choices[pair.id] = selection
    return choices


def _load_choices(case: Case, response: object) -> dict[str, str]:
    if not isinstance(response, dict):
        raise ValueError("expected a completed application reply")
    envelope = cast(dict[str, object], response)
    if envelope.get("ok") is not True:
        raise ValueError("the saved application reply is not a successful completion")
    values = exact_object(envelope.get("answers"), {pair.id for pair in case.proposals}, "reply answer")
    choices: dict[str, str] = {}
    for pair in case.proposals:
        # Review only the closed Choice. Confidence and other reply metadata
        # do not influence a graph outcome, and never appear in the report.
        value = values[pair.id]
        if not isinstance(value, dict):
            raise ValueError("expected a typed Choice answer")
        answer = cast(dict[str, object], value)
        selection = answer.get("choice")
        if answer.get("type") != "choice" or not isinstance(selection, str) or selection not in CHOICES:
            raise ValueError("saved reply selected an unoffered or untyped relationship")
        choices[pair.id] = selection
    return choices


def _path(graph: dict[str, list[tuple[str, str]]], left: str, right: str) -> list[str] | None:
    """Return the edge IDs of a shortest exact-only chain, with stable tie order."""
    queue: deque[tuple[str, list[str]]] = deque([(left, [])])
    seen = {left}
    while queue:
        node, path = queue.popleft()
        if node == right:
            return path
        for neighbor, edge in graph.get(node, ()):
            if neighbor not in seen:
                seen.add(neighbor)
                queue.append((neighbor, [*path, edge]))
    return None


def _clashes(links: tuple[Link, ...]) -> list[Conflict]:
    graph: dict[str, list[tuple[str, str]]] = {}
    for link in links:
        if link.relation == "exact":
            ident, left, right = link.pair.id, link.pair.left, link.pair.right
            graph.setdefault(left, []).append((right, ident))
            graph.setdefault(right, []).append((left, ident))
    for neighbors in graph.values():
        neighbors.sort()
    conflicts: list[Conflict] = []
    for link in sorted(links):
        if link.relation in CLASHING:
            ident, left, right = link.pair.id, link.pair.left, link.pair.right
            witness = _path(graph, left, right)
            if witness is not None:
                conflicts.append({"mapping_id": ident, "relation": link.relation, "left": left, "right": right,
                                  "exact_chain": witness})
    return conflicts


class ProposalReview(TypedDict):
    id: str
    left: str
    right: str
    choice: str
    conflicts_alone: bool | None


class Review(TypedDict):
    schema: str
    status: str
    proposals: list[ProposalReview]
    baseline_conflicts: list[Conflict]
    new_batch_conflicts: list[Conflict]


def _review(case: Case, selection: dict[str, str]) -> Review:
    baseline = _clashes(case.baseline)
    proposed = tuple(Link(pair, selection[pair.id]) for pair in case.proposals if selection[pair.id] != "abstain")
    prior_ids = {item["mapping_id"] for item in baseline}
    batch = [item for item in _clashes((*case.baseline, *proposed)) if item["mapping_id"] not in prior_ids]
    alone = {
        link.pair.id: any(item["mapping_id"] not in prior_ids for item in _clashes((*case.baseline, link)))
        for link in proposed
    }
    status = (
        "held_existing_conflict" if baseline else "held_proposed_conflict" if batch else
        "no_listed_conflict" if proposed else "no_suggestion"
    )
    return {
        "schema": "jev-fictional-vocabulary-review/v1",
        "status": status,
        "proposals": [{"id": pair.id, "left": pair.left, "right": pair.right, "choice": selection[pair.id],
                       "conflicts_alone": alone.get(pair.id)} for pair in case.proposals],
        "baseline_conflicts": baseline,
        "new_batch_conflicts": batch,
    }


def _read_pairing(case: Case, path: Path) -> dict[str, str]:
    file = _read(path, "local pairing", MAX_ARTIFACT_BYTES)
    packet = exact_object(file, {"schema", "snapshot", "recorded_choices"}, "local pairing")
    if packet["schema"] != PACKET_SCHEMA:
        raise ValueError("unsupported vocabulary local pairing schema")
    _check_snapshot(case, packet["snapshot"])
    return _read_recorded_choices(case, packet["recorded_choices"])


def _repeat_review(case: Case, a: dict[str, str], b: dict[str, str]) -> dict[str, object]:
    # Both pairings have already passed the exact case, request and Choice
    # checks. Compare saved choices and authoritative review evidence only.
    decisions = {"same_relation": 0, "different_relations": 0, "a_only_suggested": 0,
                 "b_only_suggested": 0, "both_abstained": 0}
    for proposal in case.proposals:
        left, right = a[proposal.id], b[proposal.id]
        if left == right:
            key = "both_abstained" if left == "abstain" else "same_relation"
        elif left == "abstain":
            key = "b_only_suggested"
        elif right == "abstain":
            key = "a_only_suggested"
        else:
            key = "different_relations"
        decisions[key] += 1

    a_review, b_review = _review(case, a), _review(case, b)
    a_conflicts = {row["mapping_id"]: row for row in a_review["new_batch_conflicts"]}
    b_conflicts = {row["mapping_id"]: row for row in b_review["new_batch_conflicts"]}
    shared = a_conflicts.keys() & b_conflicts.keys()
    same = sum(a_conflicts[key] == b_conflicts[key] for key in shared)
    return {
        "schema": "jev-vocabulary-repeat-review/v1",
        "proposal_count": len(case.proposals),
        "choice_agreement": decisions,
        "a": {"status": a_review["status"], "new_conflicts": len(a_conflicts)},
        "b": {"status": b_review["status"], "new_conflicts": len(b_conflicts)},
        "new_conflict_agreement": {
            "same_evidence": same,
            "changed_evidence": len(shared) - same,
            "a_only": len(a_conflicts.keys() - b_conflicts.keys()),
            "b_only": len(b_conflicts.keys() - a_conflicts.keys()),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("case", type=Path, help="bounded local vocabulary case JSON")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--request", action="store_true", help="print standalone offline jev_ask arguments")
    mode.add_argument("--freeze", action="store_true", help="freeze the validated case and generated request")
    mode.add_argument("--record", type=Path, help="associate one --reply with this frozen request")
    mode.add_argument("--review", type=Path, help="check and reduce a saved local pairing; never apply")
    mode.add_argument("--compare", nargs=2, metavar="PAIRING", type=Path,
                      help="compare two completed pairings over the same case; counts only")
    parser.add_argument("--reply", type=Path, help="saved completed application reply for --record only")
    parser.add_argument("--output", type=Path, help="write UTF-8 JSON to a new local file instead of stdout")
    args = parser.parse_args()
    try:
        if (args.record is None) != (args.reply is None):
            raise ValueError("--record and --reply must be supplied together")
        case = _load_case(_read(args.case, "vocabulary case"))
        result: dict[str, object] | Review
        if args.request:
            result = _request(case)
        elif args.freeze:
            result = _snapshot(case)
        elif args.record is not None:
            frozen = _check_snapshot(case, _read(args.record, "request snapshot", MAX_ARTIFACT_BYTES))
            choices = _load_choices(case, _read(args.reply, "reply"))
            result = {"schema": PACKET_SCHEMA, "snapshot": frozen, "recorded_choices": choices}
        elif args.compare is not None:
            a_path, b_path = args.compare
            result = _repeat_review(case, _read_pairing(case, a_path), _read_pairing(case, b_path))
        else:
            result = _review(case, _read_pairing(case, args.review))
        encoded = json.dumps(result, indent=2) + "\n"
        if args.output is not None:
            write_new_private(args.output, encoded.encode("utf-8"))
        else:
            sys.stdout.write(encoded)
    except ValueError as exc:
        print(f"jev-vocabulary-review: {exc}", file=sys.stderr)
        return 2
    except RecursionError:
        print("jev-vocabulary-review: JSON nesting exceeds the processing limit", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

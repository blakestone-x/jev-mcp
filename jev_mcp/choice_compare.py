"""Compare recorded Jev Choices, glossary and rank 1 on one saved cohort."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Literal, NamedTuple, TypedDict, cast

from ._nbest_io import exact_object
from ._rank_baseline import parse_jsonl, read_jsonl, score, utterance_id
from .glossary_eval import (
    Adapter,
    Promotions,
    Source,
    phrase_matches,
    read_glossary,
    read_reviewed_references,
    read_saved,
    score_policy,
)
from .glossary_eval import Reason as GlossaryReason
from .nbest import Decision, Observation, Reason
from .nbest_eval import Wer, distance, wer, words

SCHEMA = "jev-choice-compare/v1"
CHOICE_REASONS: tuple[Reason, ...] = (
    "acoustic_guard", "context_abstains", "context_agrees", "context_override", "context_weak", "invalid_choice",
)


class GlossaryCase(TypedDict):
    selected_rank: int
    reason: GlossaryReason
    glossary_edits: int


class ChoiceCase(TypedDict):
    selected_rank: int | None
    reason: Reason
    choice_edits: int | None


class Case(TypedDict):
    utterance_id: str
    reference_words: int
    candidate_count: int
    acoustic_top1_edits: int
    closed_set_oracle_edits: int
    glossary: GlossaryCase
    choice: ChoiceCase


class Glossary(TypedDict):
    wer: Wer
    promotions: Promotions


class Choice(TypedDict):
    selected_utterances: int
    abstained_utterances: int
    selected_only: Wer
    acoustic_on_selected: Wer
    glossary_on_selected: Wer
    reason_counts: dict[str, int]


class Pairs(TypedDict):
    choice_fewer: int
    glossary_fewer: int
    tied: int


class Comparison(TypedDict):
    schema: str
    source: Source
    references_sha256: str
    glossary_sha256: str
    choice_replay_sha256: str
    utterances: int
    acoustic_top1: Wer
    closed_set_oracle: Wer
    glossary: Glossary
    choice: Choice
    paired_on_selected: Pairs
    outcomes: list[Case]


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return cast(dict[str, object], value)


def parse_replay_observation(observation: object, saved: list[str] | None = None) -> Observation:
    """Validate the decoder ordering required by preparation, capture and cohort replay."""
    parsed = Observation.parse(observation)
    # Observation.parse sorts candidate IDs; independently validate the literal
    # saved rank order so that an out-of-order replay cannot pass by sorting.
    raw = cast(list[object], _mapping(observation)["candidates"])
    count = len(parsed.candidates) if saved is None else len(saved)
    expected = [f"h{i}" for i in range(1, count + 1)]
    if ([_mapping(row)["id"] for row in raw] != expected
            or (saved is not None and [c.text for c in parsed.candidates] != saved)):
        raise ValueError("replay candidates must exactly match saved IDs, text and rank order")
    scores = [row.acoustic_score for row in parsed.candidates]
    if any(left < right for left, right in zip(scores[:-1], scores[1:], strict=True)):
        raise ValueError("caller-supplied acoustic scores must preserve saved rank order")
    return parsed


def _decision(observation: Observation, response: object, *, require_completed_failure: bool) -> Decision:
    envelope = _mapping(response)
    ok = envelope.get("ok")
    if ok is not True and ok is not False:
        raise ValueError("recorded Choice needs a Boolean ok field")
    if ok is False:
        if "answers" in envelope:
            raise ValueError("recorded failed Choice cannot also carry answers")
        # Old replay inputs use exactly {"ok": false} for no usable reply.
        # New captures need a completed error, not the old placeholder.
        if require_completed_failure or envelope.keys() != {"ok"}:
            error = envelope.get("error")
            if not isinstance(error, str) or not error.strip():
                raise ValueError("completed failure needs a nonblank application error")
    decision = observation.decide(envelope, reject_invalid_abstention=True)
    if ok is True and decision["reason"] == "invalid_choice":
        raise ValueError("recorded successful Choice is inconsistent with this observation")
    return decision


def validate_replay(
    observation: object, response: object, saved: list[str] | None = None,
    *, prepared_request: dict[str, object] | None = None, require_completed_failure: bool = False,
) -> Decision:
    """Validate a replay, optionally checking supplied source arguments or decoder text."""
    parsed = parse_replay_observation(observation, saved)
    if prepared_request is not None and prepared_request != parsed.choice_request():
        raise ValueError("prepared request arguments differ from this observation")
    return _decision(parsed, response, require_completed_failure=require_completed_failure)


class ReplayFingerprints(TypedDict):
    observation_cohort_sha256: str
    choice_responses_sha256: str


def _fingerprints(by_case: dict[str, tuple[int, dict[str, object]]]) -> ReplayFingerprints:
    def fingerprint(field: str, domain: bytes) -> str:
        digest = sha256(domain + b"\n")
        for key in sorted(by_case):
            # Each canonical value is framed as one ASCII JSON line with its case ID.
            payload = json.dumps([key, by_case[key][1][field]], ensure_ascii=True, sort_keys=True,
                                 separators=(",", ":"), allow_nan=False)
            digest.update(payload.encode("ascii") + b"\n")
        return digest.hexdigest()

    try:
        return {
            "observation_cohort_sha256": fingerprint("observation", b"jev-choice-observations/v1"),
            "choice_responses_sha256": fingerprint("choice_response", b"jev-choice-responses/v1"),
        }
    except (ValueError, RecursionError):
        raise ValueError("Choice replay basis cannot fingerprint a non-finite or overnested value") from None


class ReplyCoverage(TypedDict):
    selected: int
    explicit_abstain: int
    acoustic_guard: int
    context_weak: int
    completed_application_failure: int
    legacy_no_usable_reply: int


class ReplaySnapshot(NamedTuple):
    decisions: dict[str, Decision]
    digest: str
    basis: ReplayFingerprints | None
    reply_coverage: ReplyCoverage


def _tally_reply(coverage: ReplyCoverage, decision: Decision, response: object) -> None:
    if decision["selected_id"] is not None:
        coverage["selected"] += 1
    elif decision["reason"] == "context_abstains":
        coverage["explicit_abstain"] += 1
    elif decision["reason"] == "acoustic_guard":
        coverage["acoustic_guard"] += 1
    elif decision["reason"] == "context_weak":
        coverage["context_weak"] += 1
    elif _mapping(response)["ok"] is False:
        # The shared replay validator already refused malformed failures.
        if _mapping(response).keys() == {"ok"}:
            coverage["legacy_no_usable_reply"] += 1
        else:
            coverage["completed_application_failure"] += 1
    else:
        raise ValueError("unclassified Choice replay decision")


def read_replay_evidence(
    path: Path | bytes, ranked: list[tuple[str, list[str]]], *, include_basis: bool = False,
) -> ReplaySnapshot:
    saved = dict(ranked)
    if any(not 2 <= len(candidates) <= 8 for candidates in saved.values()):
        raise ValueError("Choice comparison requires 2 to 8 saved candidates in every case; no truncation")
    try:
        records, digest = parse_jsonl(path) if isinstance(path, bytes) else read_jsonl(path)
    except (OSError, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable input"
        raise ValueError(f"Choice replays: {detail}") from exc
    seen: set[str] = set()
    by_case: dict[str, tuple[int, dict[str, object]]] = {}
    for number, row in records:
        try:
            record = exact_object(row, {"utterance_id", "observation", "choice_response"}, "Choice replay row")
            ident = utterance_id(record["utterance_id"], seen)
        except ValueError as exc:
            raise ValueError(f"Choice replay line {number}: {exc}") from exc
        by_case[ident] = (number, record)
    missing, extra = saved.keys() - seen, seen - saved.keys()
    if missing or extra:
        raise ValueError(f"Choice replay IDs differ from saved cohort: {len(missing)} missing, {len(extra)} extra")
    decisions: dict[str, Decision] = {}
    coverage: ReplyCoverage = {"selected": 0, "explicit_abstain": 0, "acoustic_guard": 0,
                               "context_weak": 0, "completed_application_failure": 0, "legacy_no_usable_reply": 0}
    for key, candidates in ranked:
        number, record = by_case[key]
        try:
            response = record["choice_response"]
            decisions[key] = validate_replay(record["observation"], response, candidates)
            _tally_reply(coverage, decisions[key], response)
        except ValueError as exc:
            raise ValueError(f"Choice replay line {number}: {exc}") from exc
    return ReplaySnapshot(decisions, digest, _fingerprints(by_case) if include_basis else None, coverage)


def read_replay_snapshot(
    path: Path | bytes, ranked: list[tuple[str, list[str]]], *, include_basis: bool = False,
) -> tuple[dict[str, Decision], str, ReplayFingerprints | None]:
    replay = read_replay_evidence(path, ranked, include_basis=include_basis)
    return replay.decisions, replay.digest, replay.basis


def read_replays(path: Path | bytes, ranked: list[tuple[str, list[str]]]) -> tuple[dict[str, Decision], str]:
    decisions, digest, _ = read_replay_snapshot(path, ranked)
    return decisions, digest


def score_choice_case(decision: Decision, candidates: list[str], reference: tuple[str, ...]) -> ChoiceCase:
    label = decision["selected_id"]
    rank = int(label[1:]) if label is not None else None  # frozen canonical h1..h8
    edits = distance(reference, words(candidates[rank - 1])) if rank is not None else None
    return {"selected_rank": rank, "reason": decision["reason"], "choice_edits": edits}


def _compare(
    adapter: Adapter, export: Path, references: Path, glossary: Path, replays: Path | bytes,
    *, include_basis: bool = False,
) -> tuple[Comparison, list[tuple[str, list[str]]], dict[str, tuple[str, ...]], ReplayFingerprints | None]:
    ranked, source = read_saved(adapter, export)
    refs, ref_digest = read_reviewed_references(references)
    try:
        terms, glossary_digest = read_glossary(glossary)
    except (OSError, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable input"
        raise ValueError(f"Glossary: {detail}") from exc
    decisions, replay_digest, basis = read_replay_snapshot(replays, ranked, include_basis=include_basis)
    top, oracle, baseline = score(ranked, refs)
    glossary_wer, promotions, glossary_rows = score_policy(ranked, refs, terms, baseline)
    selected = selected_words = choice_edits = acoustic_edits = glossary_edits = 0
    reasons: Counter[str] = Counter()
    pairs: Pairs = {"choice_fewer": 0, "glossary_fewer": 0, "tied": 0}
    rows: list[Case] = []
    for (key, options), prev, gloss in zip(ranked, baseline, glossary_rows, strict=True):
        choice = score_choice_case(decisions[key], options, refs[key])
        reasons[choice["reason"]] += 1
        edits = choice["choice_edits"]
        if edits is not None:
            selected += 1
            selected_words += prev["reference_words"]
            choice_edits += edits
            acoustic_edits += prev["acoustic_top1_edits"]
            glossary_edits += gloss["glossary_edits"]
            if edits < gloss["glossary_edits"]:
                pairs["choice_fewer"] += 1
            elif edits > gloss["glossary_edits"]:
                pairs["glossary_fewer"] += 1
            else:
                pairs["tied"] += 1
        rows.append({
            "utterance_id": key, "reference_words": prev["reference_words"], "candidate_count": len(options),
            "acoustic_top1_edits": prev["acoustic_top1_edits"],
            "closed_set_oracle_edits": prev["closed_set_oracle_edits"],
            "glossary": {"selected_rank": gloss["selected_rank"], "reason": gloss["reason"],
                         "glossary_edits": gloss["glossary_edits"]},
            "choice": choice,
        })
    comparison: Comparison = {
        "schema": SCHEMA, "source": source, "references_sha256": ref_digest, "glossary_sha256": glossary_digest,
        "choice_replay_sha256": replay_digest, "utterances": len(ranked),
        "acoustic_top1": top, "closed_set_oracle": oracle,
        "glossary": {"wer": glossary_wer, "promotions": promotions},
        "choice": {
            "selected_utterances": selected, "abstained_utterances": len(ranked) - selected,
            "selected_only": wer(choice_edits, selected_words),
            "acoustic_on_selected": wer(acoustic_edits, selected_words),
            "glossary_on_selected": wer(glossary_edits, selected_words),
            "reason_counts": {reason: reasons[reason] for reason in CHOICE_REASONS},
        },
        "paired_on_selected": pairs, "outcomes": rows,
    }

    return comparison, ranked, refs, basis


def compare(adapter: Adapter, export: Path, references: Path, glossary: Path, replays: Path | bytes) -> Comparison:
    return _compare(adapter, export, references, glossary, replays)[0]


class ReplayBasis(TypedDict):
    schema: Literal["jev-choice-replay-basis/v1"]
    comparison: Comparison
    fingerprints: ReplayFingerprints


def compare_basis(
    adapter: Adapter, export: Path, references: Path, glossary: Path, replays: Path | bytes,
) -> ReplayBasis:
    comparison, _, _, basis = _compare(adapter, export, references, glossary, replays, include_basis=True)
    assert basis is not None
    return {"schema": "jev-choice-replay-basis/v1", "comparison": comparison, "fingerprints": basis}


class WatchCounts(TypedDict):
    reference_present_cells: int
    reference_absent_cells: int
    reference_matches_removed: int
    reference_matches_added: int
    spurious_matches_added: int
    spurious_matches_removed: int


class WatchedOverride(WatchCounts):
    utterance_id: str


class OverrideWatch(TypedDict):
    schema: Literal["jev-choice-override-watch/v1"]
    comparison: Comparison
    watched_phrases_sha256: str
    watched_phrase_count: int
    overrides_audited: int
    totals: WatchCounts
    outcomes: list[WatchedOverride]


def compare_watched(
    adapter: Adapter, export: Path, references: Path, glossary: Path, replays: Path | bytes, watched: Path,
) -> OverrideWatch:
    """Trace phrase gains and losses only for actual Choice overrides."""
    try:
        watch, watch_digest = read_glossary(watched)
    except (OSError, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable input"
        raise ValueError(f"Watched phrases: {detail}") from exc
    phrase_count = sum(map(len, watch.values()))
    comparison, ranked, refs, _ = _compare(adapter, export, references, glossary, replays)
    outcomes: list[WatchedOverride] = []
    totals: WatchCounts = {"reference_present_cells": 0, "reference_absent_cells": 0,
                           "reference_matches_removed": 0, "reference_matches_added": 0,
                           "spurious_matches_added": 0, "spurious_matches_removed": 0}
    for case, (key, candidates) in zip(comparison["outcomes"], ranked, strict=True):
        rank = case["choice"]["selected_rank"]
        if rank is None or rank == 1:
            continue
        before = phrase_matches(candidates[0], watch)
        after = phrase_matches(candidates[rank - 1], watch)
        expected = phrase_matches(" ".join(refs[key]), watch)
        added, removed = after - before, before - after
        row: WatchedOverride = {
            "utterance_id": key, "reference_present_cells": len(expected),
            "reference_absent_cells": phrase_count - len(expected),
            "reference_matches_removed": len(removed & expected), "reference_matches_added": len(added & expected),
            "spurious_matches_added": len(added - expected), "spurious_matches_removed": len(removed - expected),
        }
        outcomes.append(row)
        for field in ("reference_present_cells", "reference_absent_cells", "reference_matches_removed",
                      "reference_matches_added", "spurious_matches_added", "spurious_matches_removed"):
            totals[field] += row[field]
    return {"schema": "jev-choice-override-watch/v1", "comparison": comparison, "watched_phrases_sha256": watch_digest,
            "watched_phrase_count": phrase_count, "overrides_audited": len(outcomes), "totals": totals,
            "outcomes": outcomes}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    arms = parser.add_mutually_exclusive_group(required=True)
    arms.add_argument("--nemo", type=Path, help="saved NeMo beam JSONL")
    arms.add_argument("--moonshine", type=Path, help="saved complete-beam Moonshine JSONL")
    parser.add_argument("--references", required=True, type=Path, help="one separate exact-cohort reference JSONL")
    parser.add_argument("--glossary", required=True, type=Path, help="separate reviewed phrase glossary JSON")
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument("--choice-replays", type=Path, help="local observations and recorded Choice JSONL")
    sources.add_argument("--completed-cases", type=Path,
                         help="review a local completed-case manifest without writing replays")
    reports = parser.add_mutually_exclusive_group()
    reports.add_argument("--watch-overrides", type=Path, help="audit fixed watched phrases on actual Choice overrides")
    reports.add_argument("--replay-basis", action="store_true",
                         help="attach separate observation and reply fingerprints")
    args = parser.parse_args()
    adapter: Adapter = "nemo" if args.nemo is not None else "moonshine"
    export = args.nemo if args.nemo is not None else args.moonshine
    try:
        replays: Path | bytes
        if args.completed_cases is not None:
            # The artifact loader reuses capture, which also uses this scorer's validator.
            from .choice_completed import read_completed_cases

            replays = read_completed_cases(args.completed_cases)
        else:
            replays = args.choice_replays
        report: Comparison | OverrideWatch | ReplayBasis
        if args.replay_basis:
            report = compare_basis(adapter, export, args.references, args.glossary, replays)
        elif args.watch_overrides is None:
            report = compare(adapter, export, args.references, args.glossary, replays)
        else:
            report = compare_watched(adapter, export, args.references, args.glossary, replays,
                                     args.watch_overrides)
    except ValueError as exc:
        print(f"jev-choice-compare: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

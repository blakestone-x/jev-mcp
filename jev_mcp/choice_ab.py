"""Compare two recorded Choice reply sets on one frozen observation cohort."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Literal, TypedDict

from ._rank_baseline import score
from .choice_capture import PrivateArguments
from .choice_compare import ReplaySnapshot, read_replay_evidence, score_choice_case
from .glossary_eval import Adapter, read_glossary, read_reviewed_references, read_saved, score_policy
from .nbest import Decision
from .nbest_eval import Wer, wer


class Paired(TypedDict):
    a_fewer: int
    b_fewer: int
    tied: int


class Metrics(TypedDict):
    a: Wer
    b: Wer
    paired: Paired


def _paired(totals: Paired, a: int, b: int) -> None:
    totals["a_fewer" if a < b else "b_fewer" if a > b else "tied"] += 1


Action = Literal["hold", "keep_acoustic", "override_acoustic"]
PairMode = Literal["action", "candidate", "reason"]


class DeltaRow(TypedDict):
    id: str
    label: Action


class DeltaPair(TypedDict):
    id: str
    baseline: str
    candidate: str


def _action(decision: Decision) -> Action:
    selected = decision["selected_id"]
    if selected is None:
        return "hold"
    return "keep_acoustic" if selected == decision["acoustic_top_id"] else "override_acoustic"


def _delta_rows(decisions: dict[str, Decision]) -> list[DeltaRow]:
    return [{"id": key, "label": _action(decision)} for key, decision in sorted(decisions.items())]


def _delta_pairs(a: dict[str, Decision], b: dict[str, Decision], mode: PairMode) -> list[DeltaPair]:
    def label(decision: Decision) -> str:
        if mode == "action":
            return _action(decision)
        if mode == "reason":
            return decision["reason"]
        # Both arms were checked against the same canonical h1..h8 candidate order.
        return decision["selected_id"] or "hold"

    return [{"id": key, "baseline": label(a[key]), "candidate": label(b[key])} for key in sorted(a)]


def _compare(
    adapter: Adapter, export: Path, references: Path, glossary: Path,
    a_replay: Path | bytes, b_replay: Path | bytes, *,
    delta_arm: Literal["a", "b"] | None = None, reply_coverage: bool = False,
    delta_pair: PairMode | None = None,
) -> tuple[dict[str, object], list[DeltaRow] | list[DeltaPair]]:
    ranked, source = read_saved(adapter, export)
    refs, refs_digest = read_reviewed_references(references)
    try:
        terms, glossary_digest = read_glossary(glossary)
    except (OSError, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable input"
        raise ValueError(f"Glossary: {detail}") from exc

    def arm(path: Path | bytes, label: str) -> ReplaySnapshot:
        try:
            return read_replay_evidence(path, ranked, include_basis=True)
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from None

    a, a_digest, a_basis, a_coverage = arm(a_replay, "A")
    b, b_digest, b_basis, b_coverage = arm(b_replay, "B")
    assert a_basis is not None and b_basis is not None
    if a_basis["observation_cohort_sha256"] != b_basis["observation_cohort_sha256"]:
        raise ValueError("A and B must have identical observations, including context and acoustic scores")

    first, _, baseline = score(ranked, refs)
    glossary_wer, _, _ = score_policy(ranked, refs, terms, baseline)
    coverage = {"both": 0, "a_only": 0, "b_only": 0, "neither": 0}
    common_words = common_a = common_b = all_a = all_b = 0
    common_pairs: Paired = {"a_fewer": 0, "b_fewer": 0, "tied": 0}
    full_pairs: Paired = common_pairs.copy()
    for (key, candidates), plain in zip(ranked, baseline, strict=True):
        left = score_choice_case(a[key], candidates, refs[key])
        right = score_choice_case(b[key], candidates, refs[key])
        left_edits, right_edits = left["choice_edits"], right["choice_edits"]
        words, top1 = plain["reference_words"], plain["acoustic_top1_edits"]
        if left_edits is not None and right_edits is not None:
            coverage["both"] += 1
            common_words += words
            common_a += left_edits
            common_b += right_edits
            _paired(common_pairs, left_edits, right_edits)
        elif left_edits is not None:
            coverage["a_only"] += 1
        elif right_edits is not None:
            coverage["b_only"] += 1
        else:
            coverage["neither"] += 1
        effective_a = top1 if left_edits is None else left_edits
        effective_b = top1 if right_edits is None else right_edits
        all_a += effective_a
        all_b += effective_b
        _paired(full_pairs, effective_a, effective_b)

    common: Metrics = {"a": wer(common_a, common_words), "b": wer(common_b, common_words), "paired": common_pairs}
    full_words = first["reference_words"]
    full: Metrics = {"a": wer(all_a, full_words), "b": wer(all_b, full_words), "paired": full_pairs}
    report: dict[str, object] = {
        "schema": "jev-choice-ab/v1",
        "source": source, "references_sha256": refs_digest, "glossary_sha256": glossary_digest,
        "observation_cohort_sha256": a_basis["observation_cohort_sha256"],
        "replies": {"a": {"archive_sha256": a_digest, "responses_sha256": a_basis["choice_responses_sha256"]},
                    "b": {"archive_sha256": b_digest, "responses_sha256": b_basis["choice_responses_sha256"]}},
        "utterances": len(ranked), "acoustic_top1": first, "glossary": glossary_wer,
        "coverage": coverage, "common_selected": common, "whole_cohort_top1_fallback": full,
    }
    if reply_coverage:
        report = {
            "schema": "jev-choice-ab-reply-coverage/v1",
            "comparison": report,
            "reply_coverage": {"a": a_coverage, "b": b_coverage},
        }
    if delta_pair is not None:
        return report, _delta_pairs(a, b, delta_pair)
    return report, _delta_rows(a if delta_arm == "a" else b) if delta_arm is not None else []


def compare(
    adapter: Adapter, export: Path, references: Path, glossary: Path, a_replay: Path, b_replay: Path,
) -> dict[str, object]:
    report, _ = _compare(adapter, export, references, glossary, a_replay, b_replay)
    return report


def _replay_input(archive: Path | None, manifest: Path | None, label: str) -> Path | bytes:
    if archive is not None:
        return archive
    assert manifest is not None
    # Use the same original-arguments check as the single-arm scorer, without
    # writing a second transcript-bearing archive.
    from .choice_completed import read_completed_cases

    try:
        return read_completed_cases(manifest)
    except ValueError as exc:
        raise ValueError(f"{label} completed cases: {exc}") from None


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    exports = parser.add_mutually_exclusive_group(required=True)
    exports.add_argument("--nemo", type=Path, help="saved NeMo beam JSONL")
    exports.add_argument("--moonshine", type=Path, help="saved Moonshine complete-beam JSONL")
    for name in ("references", "glossary"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("a", "b"):
        inputs = parser.add_mutually_exclusive_group(required=True)
        inputs.add_argument(f"--{name}-replays", type=Path, help="existing local replay JSONL")
        inputs.add_argument(f"--{name}-completed-cases", type=Path,
                            help="local completed-case manifest; no replay file is written")
    reports = parser.add_mutually_exclusive_group()
    reports.add_argument("--reply-coverage", action="store_true",
                         help="distinguish saved failures, legacy no-reply, and policy abstention counts")
    reports.add_argument("--decision-delta-arm", choices=("a", "b"),
                        help="emit this arm's IDs and decision labels as JSONL instead of the aggregate report")
    reports.add_argument("--decision-delta-pair", choices=("action", "candidate", "reason"),
                         help="emit paired A/B JSONL: actions, candidate IDs (hold if none), or decision reasons")
    args = parser.parse_args()
    adapter: Adapter = "nemo" if args.nemo is not None else "moonshine"
    try:
        a_replay = _replay_input(args.a_replays, args.a_completed_cases, "A")
        b_replay = _replay_input(args.b_replays, args.b_completed_cases, "B")
        report, rows = _compare(adapter, args.nemo if args.nemo is not None else args.moonshine,
                                args.references, args.glossary, a_replay, b_replay,
                                delta_arm=args.decision_delta_arm, delta_pair=args.decision_delta_pair,
                                reply_coverage=args.reply_coverage)
    except ValueError as exc:
        print(f"jev-choice-ab: {exc}", file=sys.stderr)
        return 2
    if args.decision_delta_arm is None and args.decision_delta_pair is None:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        sys.stdout.write("".join(json.dumps(row, allow_nan=False) + "\n" for row in rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

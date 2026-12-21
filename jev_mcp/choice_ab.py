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


class DeltaRow(TypedDict):
    id: str
    label: Literal["hold", "keep_acoustic", "override_acoustic"]


def _delta_rows(decisions: dict[str, Decision]) -> list[DeltaRow]:
    rows: list[DeltaRow] = []
    for key, decision in sorted(decisions.items()):
        selected = decision["selected_id"]
        label = ("hold" if selected is None else
                 "keep_acoustic" if selected == decision["acoustic_top_id"] else "override_acoustic")
        rows.append({"id": key, "label": label})
    return rows


def _compare(
    adapter: Adapter, export: Path, references: Path, glossary: Path, a_replay: Path, b_replay: Path,
    *, delta_arm: Literal["a", "b"] | None = None, reply_coverage: bool = False,
) -> tuple[dict[str, object], list[DeltaRow]]:
    ranked, source = read_saved(adapter, export)
    refs, refs_digest = read_reviewed_references(references)
    try:
        terms, glossary_digest = read_glossary(glossary)
    except (OSError, ValueError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable input"
        raise ValueError(f"Glossary: {detail}") from exc

    def arm(path: Path, label: str) -> ReplaySnapshot:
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
    return report, _delta_rows(a if delta_arm == "a" else b) if delta_arm is not None else []


def compare(
    adapter: Adapter, export: Path, references: Path, glossary: Path, a_replay: Path, b_replay: Path,
) -> dict[str, object]:
    report, _ = _compare(adapter, export, references, glossary, a_replay, b_replay)
    return report


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    exports = parser.add_mutually_exclusive_group(required=True)
    exports.add_argument("--nemo", type=Path, help="saved NeMo beam JSONL")
    exports.add_argument("--moonshine", type=Path, help="saved Moonshine complete-beam JSONL")
    for name in ("references", "glossary", "a-replays", "b-replays"):
        parser.add_argument("--" + name, type=Path, required=True)
    reports = parser.add_mutually_exclusive_group()
    reports.add_argument("--reply-coverage", action="store_true",
                         help="distinguish saved failures, legacy no-reply, and policy abstention counts")
    reports.add_argument("--decision-delta-arm", choices=("a", "b"),
                        help="emit this arm's IDs and decision labels as JSONL instead of the aggregate report")
    args = parser.parse_args()
    adapter: Adapter = "nemo" if args.nemo is not None else "moonshine"
    try:
        report, rows = _compare(adapter, args.nemo if args.nemo is not None else args.moonshine,
                                args.references, args.glossary, args.a_replays, args.b_replays,
                                delta_arm=args.decision_delta_arm, reply_coverage=args.reply_coverage)
    except ValueError as exc:
        print(f"jev-choice-ab: {exc}", file=sys.stderr)
        return 2
    if args.decision_delta_arm is None:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        sys.stdout.write("".join(json.dumps(row, allow_nan=False) + "\n" for row in rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

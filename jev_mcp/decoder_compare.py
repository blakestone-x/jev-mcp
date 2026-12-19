"""Compare saved NeMo and Moonshine ranks on one exact reference cohort."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TypedDict

from . import moonshine_beams, nemo_beams
from ._rank_baseline import RankOutcome, parse_references, read_jsonl, score
from .nbest_eval import Wer
from .pair_audio import check_input_receipt

SCHEMA = "jev-decoder-compare/v1"


class PairCounts(TypedDict):
    nemo_fewer: int
    moonshine_fewer: int
    tied: int


class ArmCase(TypedDict):
    candidate_count: int
    acoustic_top1_edits: int
    closed_set_oracle_edits: int


class PairedCase(TypedDict):
    utterance_id: str
    reference_words: int
    nemo: ArmCase
    moonshine: ArmCase


class Baseline(TypedDict):
    acoustic_top1: Wer
    closed_set_oracle: Wer


class Source(TypedDict):
    nemo: nemo_beams.Provenance
    moonshine: moonshine_beams.Provenance


class Comparison(TypedDict):
    schema: str
    source: Source
    references_sha256: str
    utterances: int
    nemo: Baseline
    moonshine: Baseline
    top1_pairs: PairCounts
    oracle_pairs: PairCounts
    outcomes: list[PairedCase]


def _input_error(label: str, error: Exception) -> ValueError:
    # Paths and raw content may be private; only parser-authored diagnostics are safe.
    detail = str(error) if type(error) is ValueError else "unreadable input"
    return ValueError(f"{label}: {detail}")


def _case(count: int, outcome: RankOutcome) -> ArmCase:
    return {
        "candidate_count": count,
        "acoustic_top1_edits": outcome["acoustic_top1_edits"],
        "closed_set_oracle_edits": outcome["closed_set_oracle_edits"],
    }


def _tally(counts: PairCounts, nemo: int, moonshine: int) -> None:
    if nemo < moonshine:
        counts["nemo_fewer"] += 1
    elif moonshine < nemo:
        counts["moonshine_fewer"] += 1
    else:
        counts["tied"] += 1


def compare(
    nemo_path: Path, moonshine_path: Path, references_path: Path, *, preflight_path: Path | None = None,
) -> Comparison:
    try:
        rows, nemo_digest = read_jsonl(nemo_path)
        nemo = {row["utterance_id"]: [beam["text"] for beam in row["beams"]]
                for row in nemo_beams.parse_manifest(rows)}
    except (OSError, ValueError) as exc:
        raise _input_error("NeMo", exc) from exc
    try:
        moon_source, moon_rows = moonshine_beams.parse_export(*read_jsonl(moonshine_path))
        moonshine_beams.require_complete_beams(moon_rows)
        moonshine = {row["utterance_id"]: [sequence["text"] for sequence in row["sequences"]]
                     for row in moon_rows}
    except (OSError, ValueError) as exc:
        raise _input_error("Moonshine", exc) from exc
    try:
        ref_rows, ref_digest = read_jsonl(references_path)
        refs = parse_references(ref_rows)
    except (OSError, ValueError) as exc:
        raise _input_error("References", exc) from exc

    if preflight_path is not None:
        check_input_receipt(preflight_path, reference_digest=ref_digest,
                            cases=len(refs), words=sum(map(len, refs.values())))

    expected = refs.keys()
    discrepancies: list[str] = []
    for name, arm in (("NeMo", nemo), ("Moonshine", moonshine)):
        missing, extra = expected - arm.keys(), arm.keys() - expected
        if missing or extra:
            discrepancies.append(f"{name}: {len(missing)} missing IDs, {len(extra)} extra IDs")
    if discrepancies:
        raise ValueError("cohort mismatch against the reference file; " + "; ".join(discrepancies))

    # Sort only utterance IDs, never candidates. Both arms receive one parsed set of gold references.
    ids = sorted(expected)
    nemo_top, nemo_oracle, nemo_cases = score([(key, nemo[key]) for key in ids], refs)
    moon_top, moon_oracle, moon_cases = score([(key, moonshine[key]) for key in ids], refs)
    top1_pairs: PairCounts = {"nemo_fewer": 0, "moonshine_fewer": 0, "tied": 0}
    oracle_pairs: PairCounts = {"nemo_fewer": 0, "moonshine_fewer": 0, "tied": 0}
    outcomes: list[PairedCase] = []
    for key, left, right in zip(ids, nemo_cases, moon_cases, strict=True):
        _tally(top1_pairs, left["acoustic_top1_edits"], right["acoustic_top1_edits"])
        _tally(oracle_pairs, left["closed_set_oracle_edits"], right["closed_set_oracle_edits"])
        outcomes.append({
            "utterance_id": key, "reference_words": left["reference_words"],
            "nemo": _case(len(nemo[key]), left), "moonshine": _case(len(moonshine[key]), right),
        })
    return {
        "schema": SCHEMA,
        "source": {
            "nemo": {"reader_contract": nemo_beams.READER_CONTRACT, "beams_sha256": nemo_digest},
            "moonshine": moon_source,
        },
        "references_sha256": ref_digest,
        "utterances": len(ids),
        "nemo": {"acoustic_top1": nemo_top, "closed_set_oracle": nemo_oracle},
        "moonshine": {"acoustic_top1": moon_top, "closed_set_oracle": moon_oracle},
        "top1_pairs": top1_pairs, "oracle_pairs": oracle_pairs, "outcomes": outcomes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--nemo", required=True, type=Path, help="raw stored NeMo beam manifest JSONL")
    parser.add_argument("--moonshine", required=True, type=Path, help="raw stored Moonshine export JSONL")
    parser.add_argument("--references", required=True, type=Path, help="one shared, reviewed reference JSONL")
    parser.add_argument("--preflight", type=Path, help="optional jev-pair-inputs/v1 reference readback receipt")
    args = parser.parse_args()
    try:
        report = compare(args.nemo, args.moonshine, args.references, preflight_path=args.preflight)
    except ValueError as exc:
        print(f"jev-decoder-compare: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

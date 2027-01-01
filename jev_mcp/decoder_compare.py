"""Compare saved NeMo and Moonshine ranks on one exact reference cohort."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import NamedTuple, TypedDict

from . import moonshine_beams, nemo_beams
from ._local_output import write_new_private
from ._rank_baseline import RankOutcome, parse_references, read_jsonl, score
from ._slice_manifest import SliceManifest, read_slice_manifest
from .nbest_eval import Wer, wer
from .pair_audio import AudioAnchor, bind, check_input_receipt

SCHEMA = "jev-decoder-compare/v1"
SAVED_DEPTH_LIMIT = 32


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


class SliceMetrics(TypedDict):
    utterances: int
    nemo: Baseline
    moonshine: Baseline
    top1_pairs: PairCounts
    oracle_pairs: PairCounts


class Slice(SliceMetrics):
    slice: str


class SliceComparison(TypedDict):
    schema: str
    source: Source
    references_sha256: str
    slice_manifest_sha256: str
    overall: SliceMetrics
    slices: list[Slice]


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


def _verify_bound_snapshots(
    anchor: AudioAnchor, nemo_dir: Path, moonshine_dir: Path,
    nemo_path: Path, moonshine_path: Path, nemo_sha256: str, moonshine_sha256: str,
) -> None:
    try:
        receipt = bind(nemo_dir, moonshine_dir, nemo_path, moonshine_path)
    except (OSError, RuntimeError, ValueError) as exc:
        raise _input_error("Paired binding", exc) from exc
    if any(receipt["audio"][field] != anchor[field]
           for field in ("cohort_sha256", "verified_cases", "verified_bytes_per_arm")):
        raise ValueError("paired WAV cohort differs from the preflight receipt")
    if (receipt["exports"]["nemo"]["sha256"] != nemo_sha256
            or receipt["exports"]["moonshine"]["sha256"] != moonshine_sha256):
        raise ValueError("raw export bytes changed between scoring snapshot and binding")


class Cohort(NamedTuple):
    nemo: dict[str, list[str]]
    moonshine: dict[str, list[str]]
    refs: dict[str, tuple[str, ...]]
    source: Source
    references_sha256: str


def load_cohort(
    nemo_path: Path, moonshine_path: Path, references_path: Path, *, preflight_path: Path | None = None,
    audio_dirs: tuple[Path, Path] | None = None, slice_manifest: SliceManifest | None = None,
) -> Cohort:
    """Read both saved rankings and references once, requiring an exact three-way join."""
    if audio_dirs is not None and preflight_path is None:
        raise ValueError("paired WAV verification requires the original --preflight receipt")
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

    if slice_manifest is not None:
        slice_manifest.check_cohort(refs.keys())

    if preflight_path is not None:
        anchor = check_input_receipt(preflight_path, reference_digest=ref_digest,
                                     cases=len(refs), words=sum(map(len, refs.values())),
                                     slice_digest=slice_manifest.digest if slice_manifest is not None else None)
        if audio_dirs is not None:
            _verify_bound_snapshots(anchor, *audio_dirs, nemo_path, moonshine_path,
                                    nemo_digest, moon_source["export_sha256"])

    expected = refs.keys()
    discrepancies: list[str] = []
    for name, arm in (("NeMo", nemo), ("Moonshine", moonshine)):
        missing, extra = expected - arm.keys(), arm.keys() - expected
        if missing or extra:
            discrepancies.append(f"{name}: {len(missing)} missing IDs, {len(extra)} extra IDs")
    if discrepancies:
        raise ValueError("cohort mismatch against the reference file; " + "; ".join(discrepancies))

    source: Source = {
        "nemo": {"reader_contract": nemo_beams.READER_CONTRACT, "beams_sha256": nemo_digest},
        "moonshine": moon_source,
    }
    return Cohort(nemo, moonshine, refs, source, ref_digest)


def compare(
    nemo_path: Path, moonshine_path: Path, references_path: Path, *, preflight_path: Path | None = None,
    audio_dirs: tuple[Path, Path] | None = None, expected_saved_candidates: int | None = None,
    slice_manifest: SliceManifest | None = None,
) -> Comparison:
    if expected_saved_candidates is not None and (
        type(expected_saved_candidates) is not int or not 1 <= expected_saved_candidates <= SAVED_DEPTH_LIMIT
    ):
        raise ValueError("expected saved candidate count must be an integer from 1 to 32")
    nemo, moonshine, refs, source, ref_digest = load_cohort(
        nemo_path, moonshine_path, references_path, preflight_path=preflight_path,
        audio_dirs=audio_dirs, slice_manifest=slice_manifest,
    )
    if expected_saved_candidates is not None:
        k = expected_saved_candidates
        wrong_depth: list[str] = []
        for name, arm in (("NeMo", nemo), ("Moonshine", moonshine)):
            short = sum(len(row) < k for row in arm.values())
            long = sum(len(row) > k for row in arm.values())
            if short or long:
                wrong_depth.append(f"{name}: {short} below, {long} above")
        if wrong_depth:
            raise ValueError(f"expected exactly {k} saved candidates per case in both arms; " + "; ".join(wrong_depth))

    # Sort only utterance IDs, never candidates. Both arms receive one parsed set of gold references.
    ids = sorted(refs)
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
        "source": source,
        "references_sha256": ref_digest,
        "utterances": len(ids),
        "nemo": {"acoustic_top1": nemo_top, "closed_set_oracle": nemo_oracle},
        "moonshine": {"acoustic_top1": moon_top, "closed_set_oracle": moon_oracle},
        "top1_pairs": top1_pairs, "oracle_pairs": oracle_pairs, "outcomes": outcomes,
    }


def _slice_metrics(outcomes: list[PairedCase]) -> SliceMetrics:
    words = sum(row["reference_words"] for row in outcomes)
    totals: dict[str, Baseline] = {}
    for arm in ("nemo", "moonshine"):
        values = [row["nemo"] if arm == "nemo" else row["moonshine"] for row in outcomes]
        totals[arm] = {
            "acoustic_top1": wer(sum(row["acoustic_top1_edits"] for row in values), words),
            "closed_set_oracle": wer(sum(row["closed_set_oracle_edits"] for row in values), words),
        }
    top1: PairCounts = {"nemo_fewer": 0, "moonshine_fewer": 0, "tied": 0}
    oracle: PairCounts = top1.copy()
    for row in outcomes:
        left, right = row["nemo"], row["moonshine"]
        _tally(top1, left["acoustic_top1_edits"], right["acoustic_top1_edits"])
        _tally(oracle, left["closed_set_oracle_edits"], right["closed_set_oracle_edits"])
    return {"utterances": len(outcomes), "nemo": totals["nemo"], "moonshine": totals["moonshine"],
            "top1_pairs": top1, "oracle_pairs": oracle}


def summarize_slices(report: Comparison, path: Path) -> SliceComparison:
    """Join caller-defined slice tags to already evaluated cases; no scoring is repeated."""
    manifest = read_slice_manifest(path)
    manifest.check_cohort({row["utterance_id"] for row in report["outcomes"]})
    return _summarize_slices(report, manifest)


def _summarize_slices(report: Comparison, manifest: SliceManifest) -> SliceComparison:
    groups: dict[str, list[PairedCase]] = {}
    for outcome in report["outcomes"]:
        groups.setdefault(manifest.assignments[outcome["utterance_id"]], []).append(outcome)

    slices: list[Slice] = [{"slice": name, **_slice_metrics(group)} for name, group in sorted(groups.items())]
    return {
        "schema": "jev-decoder-slices/v1",
        "source": report["source"],
        "references_sha256": report["references_sha256"],
        "slice_manifest_sha256": manifest.digest,
        "overall": {
            "utterances": report["utterances"], "nemo": report["nemo"], "moonshine": report["moonshine"],
            "top1_pairs": report["top1_pairs"], "oracle_pairs": report["oracle_pairs"],
        },
        "slices": slices,
    }


def _saved_depth(value: str) -> int:
    if len(value) <= 2 and value.isascii() and value.isdecimal() and 1 <= int(value) <= SAVED_DEPTH_LIMIT:
        return int(value)
    raise argparse.ArgumentTypeError("expected an integer from 1 to 32")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--nemo", required=True, type=Path, help="raw stored NeMo beam manifest JSONL")
    parser.add_argument("--moonshine", required=True, type=Path, help="raw stored Moonshine export JSONL")
    parser.add_argument("--references", required=True, type=Path, help="one shared, reviewed reference JSONL")
    parser.add_argument("--preflight", type=Path, help="optional reference and declared-slice readback receipt")
    parser.add_argument("--nemo-dir", type=Path, help="reverify preflight WAVs and bind the exact exports (both dirs)")
    parser.add_argument("--moonshine-dir", type=Path, help="the other preflight arm directory")
    parser.add_argument("--expected-saved-candidates", type=_saved_depth,
                        help="require this many saved candidates in every case in both arms (1–32)")
    parser.add_argument("--slice-manifest", type=Path, help="counts-only overview with one declared slice per case")
    parser.add_argument("--output", type=Path, help="save UTF-8 JSON to a new local file instead of stdout")
    args = parser.parse_args()
    try:
        if (args.nemo_dir is None) != (args.moonshine_dir is None):
            raise ValueError("supply both --nemo-dir and --moonshine-dir, or neither")
        dirs = None if args.nemo_dir is None else (args.nemo_dir, args.moonshine_dir)
        manifest = None if args.slice_manifest is None else read_slice_manifest(args.slice_manifest)
        report = compare(args.nemo, args.moonshine, args.references, preflight_path=args.preflight,
                         audio_dirs=dirs, expected_saved_candidates=args.expected_saved_candidates,
                         slice_manifest=manifest)
        payload = report if manifest is None else _summarize_slices(report, manifest)
        encoded = json.dumps(payload, indent=2, allow_nan=False)
        if args.output is not None:
            write_new_private(args.output, (encoded + "\n").encode("utf-8"))
    except ValueError as exc:
        print(f"jev-decoder-compare: {exc}", file=sys.stderr)
        return 2
    if args.output is None:
        print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

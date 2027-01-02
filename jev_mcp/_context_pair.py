"""Compare saved context trials against one preflight WAV and reference cohort."""

import json
from pathlib import Path
from typing import NamedTuple, cast

from ._context_trial import ClipEdits, score_bound_replies
from ._group_effect import group_effect
from ._rank_baseline import parse_references
from .glossary_eval import Adapter
from .pair_audio import bind, check_input_receipt, read_paired_input_rows


def _effect(neutral: int, prior: int) -> str:
    if prior == neutral:
        return "same"
    return "better" if prior < neutral else "worse"


def _matched(nemo: ClipEdits, moonshine: ClipEdits) -> dict[str, object]:
    if nemo.keys() != moonshine.keys():
        raise ValueError("context trials cover different clips")
    labels = ("better", "same", "worse")
    effects: dict[str, dict[str, int]] = {label: dict.fromkeys(labels, 0) for label in labels}
    prior = {"nemo_better": 0, "moonshine_better": 0, "tied": 0}
    for key, left in nemo.items():
        right = moonshine[key]
        effects[_effect(*left)][_effect(*right)] += 1
        if left[1] == right[1]:
            prior["tied"] += 1
        else:
            prior["nemo_better" if left[1] < right[1] else "moonshine_better"] += 1
    return {"effects": effects, "prior": prior}


def has_failures(report: dict[str, object]) -> bool:
    for name in ("nemo", "moonshine"):
        trial = cast(dict[str, dict[str, dict[str, int]]], report[name])
        for arm in ("neutral", "prior"):
            coverage = trial[arm]["coverage"]
            if coverage["completed_application_failure"] or coverage["legacy_no_usable_reply"]:
                return True
    return False


class _Run(NamedTuple):
    report: dict[str, object]
    edits: dict[str, ClipEdits]


def _runs(root: Path, preflight: Path, reply_dirs: tuple[Path, ...], *, collect_edits: bool) -> list[_Run]:
    """Only the reply directory varies. Share the WAV binding, plan and references."""
    rows, ref_digest = read_paired_input_rows(root / "references.jsonl", "references")
    refs = parse_references(rows)
    words = sum(map(len, refs.values()))
    anchor = check_input_receipt(preflight, reference_digest=ref_digest, cases=len(refs), words=words)
    bound = bind(root / "nemo", root / "moonshine", root / "nemo-beams.jsonl", root / "moonshine-beams.jsonl")
    if any(bound["audio"][key] != anchor[key]
           for key in ("cohort_sha256", "verified_cases", "verified_bytes_per_arm")):
        raise ValueError("paired WAV cohort differs from preflight")

    # Both receipts must match these same plan bytes. Each replay also checks
    # the export digest of the snapshot it actually scores against the binding.
    plan = read_paired_input_rows(root / "plan.jsonl", "plan")

    def trial(directory: Path, adapter: Adapter, edits: ClipEdits) -> dict[str, object]:
        receipt = root / f"{adapter}-receipt.json"
        replies = directory / f"{adapter}-replies.jsonl"
        if receipt.is_symlink() or replies.is_symlink():
            raise ValueError("expected local trial files")
        return score_bound_replies(
            root / f"{adapter}-beams.jsonl", plan, refs, replies, receipt=receipt, adapter=adapter,
            export_digest=bound["exports"][adapter]["sha256"], clip_edits=edits if collect_edits else None,
        )

    results: list[_Run] = []
    for directory in reply_dirs:
        edits: dict[str, ClipEdits] = {"nemo": {}, "moonshine": {}}
        report: dict[str, object] = {
            "schema": "jev-context-pair/v1",
            "cases": len(refs),
            "reference_words": words,
            "nemo": trial(directory, "nemo", edits["nemo"]),
            "moonshine": trial(directory, "moonshine", edits["moonshine"]),
            "binding_sha256": bound["binding_sha256"],
            "references_sha256": ref_digest,
            "plan_sha256": plan[1],
        }
        results.append(_Run(report, edits))
    return results


def compare(
    root: Path, preflight: Path, *, matched: bool = False, groups: Path | None = None,
) -> dict[str, object]:
    """Verify the local bundle and score both adapters, not caller-supplied summaries."""
    report, edits = _runs(root, preflight, (root,), collect_edits=matched or groups is not None)[0]
    if matched:
        report["matched"] = _matched(edits["nemo"], edits["moonshine"])
    if groups is not None:
        report["group_effect"] = group_effect(groups, edits["nemo"], edits["moonshine"])
    return report


def exact_pairs(root: Path, preflight: Path, candidate: Path, *, edit_counts: bool = False) -> bytes:
    """Export Decision Delta labels for prior-context edits after top-1 fallback."""
    # Check file identity, not content: independent runs may agree byte for byte.
    names = ("nemo-replies.jsonl", "moonshine-replies.jsonl")
    if root.samefile(candidate) or any((root / a).samefile(candidate / b) for a in names for b in names):
        raise ValueError("expected separate baseline and candidate replies")

    def label(edits: int) -> str:
        if edit_counts:
            return str(edits)
        return "exact" if edits == 0 else "inexact"

    baseline, replay = _runs(root, preflight, (root, candidate), collect_edits=True)
    if has_failures(baseline.report) or has_failures(replay.report):
        raise ValueError("failed or unusable replies")

    lines: list[str] = []
    for adapter in ("nemo", "moonshine"):
        left, right = baseline.edits[adapter], replay.edits[adapter]
        if left.keys() != right.keys():
            raise ValueError("replays cover different clips")
        for key in sorted(left):
            row = {
                "id": f"{adapter}:{key}",
                "baseline": label(left[key][1]),
                "candidate": label(right[key][1]),
            }
            lines.append(json.dumps(row, separators=(",", ":")) + "\n")
    return "".join(lines).encode("utf-8")

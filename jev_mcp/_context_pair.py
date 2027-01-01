"""Compare saved context trials against one preflight WAV and reference cohort."""

from pathlib import Path

from ._context_trial import ClipEdits, score_bound_replies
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


def compare(root: Path, preflight: Path, *, matched: bool = False) -> dict[str, object]:
    """Verify the local bundle and score both adapters, not caller-supplied summaries."""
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

    def trial(adapter: Adapter, edits: ClipEdits) -> dict[str, object]:
        receipt = root / f"{adapter}-receipt.json"
        replies = root / f"{adapter}-replies.jsonl"
        if receipt.is_symlink() or replies.is_symlink():
            raise ValueError("expected local trial files")
        return score_bound_replies(
            root / f"{adapter}-beams.jsonl", plan, refs, replies, receipt=receipt, adapter=adapter,
            export_digest=bound["exports"][adapter]["sha256"], clip_edits=edits if matched else None,
        )

    nemo: ClipEdits = {}
    moonshine: ClipEdits = {}
    report: dict[str, object] = {
        "schema": "jev-context-pair/v1",
        "cases": len(refs),
        "reference_words": words,
        "nemo": trial("nemo", nemo),
        "moonshine": trial("moonshine", moonshine),
        "binding_sha256": bound["binding_sha256"],
        "references_sha256": ref_digest,
        "plan_sha256": plan[1],
    }
    if matched:
        report["matched"] = _matched(nemo, moonshine)
    return report

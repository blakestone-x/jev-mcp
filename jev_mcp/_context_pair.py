"""Compare saved context trials against one preflight WAV and reference cohort."""

from pathlib import Path

from ._context_trial import score_bound_replies
from ._rank_baseline import parse_references
from .glossary_eval import Adapter
from .pair_audio import bind, check_input_receipt, read_paired_input_rows


def compare(root: Path, preflight: Path) -> dict[str, object]:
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

    def trial(adapter: Adapter) -> dict[str, object]:
        receipt = root / f"{adapter}-receipt.json"
        replies = root / f"{adapter}-replies.jsonl"
        if receipt.is_symlink() or replies.is_symlink():
            raise ValueError("expected local trial files")
        return score_bound_replies(
            root / f"{adapter}-beams.jsonl", plan, refs, replies, receipt=receipt, adapter=adapter,
            export_digest=bound["exports"][adapter]["sha256"],
        )

    return {
        "schema": "jev-context-pair/v1",
        "cases": len(refs),
        "reference_words": words,
        "nemo": trial("nemo"),
        "moonshine": trial("moonshine"),
        "binding_sha256": bound["binding_sha256"],
        "references_sha256": ref_digest,
        "plan_sha256": plan[1],
    }
